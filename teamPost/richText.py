"""게시글 본문 HTML 정리

받은 HTML 을 고쳐 쓰지 않고, 글자와 허용한 서식만 읽어 처음부터 새로 만듭니다.
허용하지 않은 태그·속성(script, onclick, style 의 다른 값 등)은 결과에 들어갈 방법이 없습니다.
서식 값은 프론트엔드 src/components/richText.tsx 와 같아야 합니다.
"""
import re
from html import escape
from html.parser import HTMLParser
from itertools import groupby
from typing import NamedTuple

COLORS = {'#6b7684', '#d92d3b', '#b25e00', '#15904a', '#1b64da', '#7c3aed'}
BACKGROUNDS = {'#fff3bf', '#ffe0e3', '#ffe8cc', '#d3f9d8', '#d0ebff', '#e9ddff'}
SIZES = {'13px', '20px', '24px', '30px'}
ALIGNS = {'center', 'right'}
LINK = re.compile(r'https?://[^\s<>"\']{1,500}', re.I)
IMAGE = re.compile(r'/team_post/image/([1-9]\d{0,8})')
YOUTUBE = re.compile(r'[A-Za-z0-9_-]{11}')

BLOCKS = {'p', 'div', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'pre', 'tr'}
SKIP = {'script', 'style', 'template', 'iframe', 'object', 'svg', 'math', 'noscript', 'title', 'textarea'}
MARKS = {'strong': 'b', 'b': 'b', 'em': 'i', 'i': 'i', 'u': 'u', 's': 's', 'strike': 's', 'del': 's'}

class Cleaned(NamedTuple):
    html: str
    text: str    # 서식을 뺀 글자
    images: list  # 본문에 든 사진 번호
    media: bool  # 사진이나 영상이 있는지 (글자 없이 사진만 올릴 수 있게)

def _styles(value: str) -> dict:
    out = {}
    for part in (value or '').split(';'):
        key, _, v = part.partition(':')
        v = v.strip().lower()
        rgb = re.fullmatch(r'rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)', v)
        out[key.strip().lower()] = '#' + ''.join(f'{int(n):02x}' for n in rgb.groups()) if rgb else v
    return out

def _span_marks(style: str) -> dict:
    """style 에서 허용한 색·배경색·크기만"""
    s = _styles(style)
    marks = {}
    if s.get('color') in COLORS:
        marks['color'] = s['color']
    if s.get('background-color') in BACKGROUNDS:
        marks['background'] = s['background-color']
    if s.get('font-size') in SIZES:
        marks['size'] = s['font-size']
    return marks

class _Reader(HTMLParser):
    """문서를 줄(문단·사진·영상·구분선) 목록으로 읽음. 인용구와 목록은 줄이 어느 묶음에 속하는지로 나타냄"""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks = []      # {kind, group, align, runs} 또는 {kind: hr|img|yt, value}
        self.current = None   # 쓰고 있는 문단
        self.marks = []       # 열린 서식 태그
        self.groups = []      # 열린 인용구·목록 (tag, 번호)
        self.group_no = 0
        self.skip = 0

    def _open(self, align=None, keep=False):
        self._close()
        kind, group = next(((t, n) for t, n in reversed(self.groups) if t in ('ul', 'ol')),
                           self.groups[-1] if self.groups else ('p', 0))
        self.current = {'kind': kind, 'group': group, 'align': align if align in ALIGNS else None, 'runs': [], 'keep': keep}

    def _close(self):
        if self.current and (self.current['runs'] or self.current['keep']):
            self.blocks.append(self.current)
        self.current = None

    def _single(self, kind, value=''):
        self._close()
        self.blocks.append({'kind': kind, 'group': 0, 'value': value})

    def _add(self, text):
        marks = {}
        for _, m in self.marks:
            marks.update(m)
        if self.current is None:
            if not text.strip():
                return  # 태그 사이 공백
            self._open()
        runs = self.current['runs']
        if runs and runs[-1][1] == marks:
            runs[-1] = (runs[-1][0] + text, marks)
        else:
            runs.append((text, marks))

    def handle_starttag(self, tag, attrs):
        attrs = {k: v or '' for k, v in attrs}
        if tag in SKIP:
            self.skip += 1
        elif self.skip:
            return
        elif tag == 'br':
            if self.current is None:
                self._open()
            self.current['runs'].append(('\n', None))
        elif tag == 'hr':
            self._single('hr')
        elif tag == 'img':
            src = IMAGE.fullmatch(attrs.get('src', ''))
            if src:
                self._single('img', int(src.group(1)))
        elif tag == 'div' and YOUTUBE.fullmatch(attrs.get('data-youtube', '')):
            self._single('yt', attrs['data-youtube'])
        elif tag in ('blockquote', 'ul', 'ol'):
            self._close()
            self.group_no += 1
            self.groups.append((tag, self.group_no))
        elif tag == 'li':
            self._open()
        elif tag in BLOCKS:
            self._open(_styles(attrs.get('style')).get('text-align'), keep=tag == 'p')
        elif tag in MARKS:
            self.marks.append((tag, {MARKS[tag]: True}))
        elif tag == 'span':
            self.marks.append((tag, _span_marks(attrs.get('style'))))
        elif tag == 'a':
            self.marks.append((tag, {'link': attrs['href']} if LINK.fullmatch(attrs.get('href', '')) else {}))

    def handle_startendtag(self, tag, attrs):
        if tag in ('br', 'hr', 'img'):
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
        elif self.skip:
            return
        elif tag in BLOCKS or tag == 'li':
            self._close()
        elif tag in ('blockquote', 'ul', 'ol'):
            self._close()
            self._pop(self.groups, tag)
        else:
            self._pop(self.marks, tag)

    @staticmethod
    def _pop(stack, tag):
        for i in range(len(stack) - 1, -1, -1):
            if stack[i][0] == tag:
                del stack[i]
                return

    def handle_data(self, data):
        if not self.skip and data:
            self._add(data)

def _run(text: str, marks) -> str:
    if marks is None:
        return '<br>'
    html = escape(text)
    for mark, tag in (('s', 's'), ('u', 'u'), ('i', 'em'), ('b', 'strong')):
        if marks.get(mark):
            html = f'<{tag}>{html}</{tag}>'
    style = '; '.join(f'{css}: {marks[m]}' for m, css in (
        ('color', 'color'), ('background', 'background-color'), ('size', 'font-size')) if m in marks)
    if style:
        html = f'<span style="{style}">{html}</span>'
    return f'<a href="{escape(marks["link"])}">{html}</a>' if 'link' in marks else html

def _block(b: dict) -> str:
    if b['kind'] == 'hr':
        return '<hr>'
    if b['kind'] == 'img':
        return f'<img src="/team_post/image/{b["value"]}">'
    if b['kind'] == 'yt':
        return f'<div data-youtube="{b["value"]}"></div>'
    align = f' style="text-align: {b["align"]}"' if b['align'] else ''
    return f'<p{align}>' + ''.join(_run(t, m) for t, m in b['runs']) + '</p>'

def clean(html: str) -> Cleaned:
    reader = _Reader()
    reader.feed(html)
    reader.close()
    reader._close()
    out = []
    for (kind, group), items in groupby(reader.blocks, key=lambda b: (b['kind'], b['group'])):
        parts = [_block(b) for b in items]
        if kind == 'blockquote':
            out.append('<blockquote>' + ''.join(parts) + '</blockquote>')
        elif kind in ('ul', 'ol'):
            out.append(f'<{kind}>' + ''.join(f'<li>{p}</li>' for p in parts) + f'</{kind}>')
        else:
            out.extend(parts)
    return Cleaned(
        ''.join(out),
        '\n'.join(''.join(t for t, _ in b['runs']) for b in reader.blocks if 'runs' in b),
        list(dict.fromkeys(b['value'] for b in reader.blocks if b['kind'] == 'img')),
        any(b['kind'] in ('img', 'yt') for b in reader.blocks),
    )

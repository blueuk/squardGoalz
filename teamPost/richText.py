"""게시글 본문 HTML 정리

받은 HTML 을 고쳐 쓰지 않고, 글자와 허용한 서식만 읽어 처음부터 새로 만듭니다.
허용하지 않은 태그·속성(script, onclick, style 의 다른 값 등)은 결과에 들어갈 방법이 없습니다.
서식 값은 프론트엔드 src/components/richText.tsx 와 같아야 합니다.
"""
import re
from html import escape
from html.parser import HTMLParser

COLORS = {'#6b7684', '#d92d3b', '#b25e00', '#15904a', '#1b64da', '#7c3aed'}
SIZES = {'13px', '20px', '24px'}
BLOCKS = {'p', 'div', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'blockquote', 'pre', 'tr'}
SKIP = {'script', 'style', 'template', 'iframe', 'object', 'svg', 'math', 'noscript', 'title', 'textarea'}
MARKS = {'strong': 'b', 'b': 'b', 'em': 'i', 'i': 'i', 'u': 'u'}

def _style(value: str) -> dict:
    """style 에서 허용한 색·크기만"""
    marks = {}
    for part in (value or '').split(';'):
        key, _, v = part.partition(':')
        key, v = key.strip().lower(), v.strip().lower()
        rgb = re.fullmatch(r'rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)', v)
        if rgb:
            v = '#' + ''.join(f'{int(n):02x}' for n in rgb.groups())
        if key == 'color' and v in COLORS:
            marks['color'] = v
        elif key == 'font-size' and v in SIZES:
            marks['size'] = v
    return marks

class _Reader(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.paragraphs = [[]]  # 문단마다 (글자, 서식) 목록
        self.stack = []         # 열린 서식 태그
        self.skip = 0

    def _new_paragraph(self):
        if self.paragraphs[-1]:
            self.paragraphs.append([])

    def handle_starttag(self, tag, attrs):
        if tag in SKIP:
            self.skip += 1
        elif tag == 'br':
            self.paragraphs[-1].append(('\n', {}))
        elif tag in BLOCKS:
            self._new_paragraph()
        elif tag in MARKS:
            self.stack.append((tag, {MARKS[tag]: True}))
        elif tag == 'span':
            self.stack.append((tag, _style(dict(attrs).get('style'))))

    def handle_startendtag(self, tag, attrs):
        if tag == 'br':
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in BLOCKS:
            if tag == 'p' and not self.paragraphs[-1]:
                self.paragraphs[-1].append(('', {}))  # 빈 줄 유지
            self._new_paragraph()
        else:
            for i in range(len(self.stack) - 1, -1, -1):
                if self.stack[i][0] == tag:
                    del self.stack[i]
                    break

    def handle_data(self, data):
        if self.skip or not data:
            return
        marks = {}
        for _, m in self.stack:
            marks.update(m)
        self.paragraphs[-1].append((data, marks))

def _run(text: str, marks: dict) -> str:
    if text == '\n' and not marks:
        return '<br>'
    html = escape(text)
    for mark, tag in (('u', 'u'), ('i', 'em'), ('b', 'strong')):
        if marks.get(mark):
            html = f'<{tag}>{html}</{tag}>'
    style = '; '.join(f'{k}: {marks[m]}' for m, k in (('color', 'color'), ('size', 'font-size')) if m in marks)
    return f'<span style="{style}">{html}</span>' if style else html

def clean(html: str) -> tuple:
    """(정리한 HTML, 서식을 뺀 글자)"""
    reader = _Reader()
    reader.feed(html)
    reader.close()
    paragraphs = [p for p in reader.paragraphs if p]
    text = '\n'.join(''.join(t for t, _ in p) for p in paragraphs)
    return ''.join('<p>' + ''.join(_run(t, m) for t, m in p) + '</p>' for p in paragraphs), text

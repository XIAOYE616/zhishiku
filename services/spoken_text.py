"""Plain text for speech/subtitles; preserve the original Markdown in history."""
import html
import re


def spoken_text(text):
    text=html.unescape(text or '')
    text=re.sub(r'(?m)^\s*(`{3,}|~{3,})[^\n]*\n?', '', text)
    text=re.sub(r'!\[([^\]]*)\]\([^)]*\)', r'\1', text)
    text=re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', text)
    text=re.sub(r'\[\d+(?:\s*[,，]\s*\d+)*\]', '', text)
    text=re.sub(r'https?://\S+', '', text)
    text=re.sub(r'(?m)^\s{0,3}#{1,6}\s*', '', text)
    text=re.sub(r'(?m)^\s*(?:>\s*)+', '', text)
    text=re.sub(r'(?m)^\s*[-+*]\s+(?:\[[ xX]\]\s*)?', '', text)
    text=re.sub(r'(?m)^\s*(\d+)[.)]\s+', r'\1、', text)
    text=re.sub(r'(?m)^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?\s*$', '', text)
    text=re.sub(r'(?m)^\s*[-*_]{3,}\s*$', '', text)
    text=re.sub(r'(?m)^\s*\|(.+)\|\s*$',lambda m:m.group(1).replace('|','，'),text)
    text=text.replace('**','').replace('__','').replace('~~','').replace('`','')
    text=re.sub(r'(?<!\w)\*(?=\S)|(?<=\S)\*(?!\w)', '', text)
    text=re.sub(r'<\/?[A-Za-z][^>]*>', '', text)
    text=re.sub(r'[ \t]+',' ',text)
    return re.sub(r'\n\s*\n+','\n',text).strip()

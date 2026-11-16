"""Explicit user restrictions on network access; no topic classification."""
import re

OPT_OUT = re.compile(r'不要联网|不用联网|别联网|禁止联网|不联网|只[查用看].{0,5}知识库')

"""Everything PinCapture says on the screen is in one style: 해요체. Not 합니다, and not 반말.

It reads the source, so that messages which hardly ever appear are checked too.
Created: 2026-12-31 by Claude Code
"""
import ast
import re
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "pincapture.py"
CONSOLE = {"print", "_log_exc", "add_argument"}                      # for the log and the command line


def _texts(tree):
    """(line, text) of every Korean text that is not a docstring or for the console. {} stands for a value in it."""
    skip = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr):
            skip.add(body[0].value)
        if isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) in CONSOLE:
            skip.update(ast.walk(node))
        if isinstance(node, ast.JoinedStr):
            skip.update(part for part in node.values if isinstance(part, ast.Constant))
    for node in ast.walk(tree):
        if node in skip:
            continue
        if isinstance(node, ast.JoinedStr):
            text = "".join(str(part.value) if isinstance(part, ast.Constant) else "{}" for part in node.values)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            text = node.value
        else:
            continue
        if re.search("[가-힣]", text):
            yield node.lineno, text


def _other_style(text):
    """The sentences that end another way. Labels such as '저장 폴더' or '단축키: 없음' are not sentences."""
    for sentence in re.split(r"\n|(?<=[.?!])\s+|\s+·\s+", text):
        sentence = sentence.strip()
        if re.search(r"[가-힣]", sentence) and re.search(
                r"(?<!요)[.?!]\)?$|(다|돼|해|줘|봐|어|야|[이가] [없있]음)$", sentence):
            yield sentence


def test_the_check_itself():
    assert list(_other_style("불러오지 못했습니다.\n다시 해 주세요.")) == ["불러오지 못했습니다."]
    assert list(_other_style("켜 두면 이렇게 됩니다. 이 기능은 꺼도 돼요.")) == ["켜 두면 이렇게 됩니다."]
    assert list(_other_style("예상치 못한 오류로 종료돼.")) and list(_other_style("필요한 패키지가 없음"))
    assert not list(_other_style("단축키: 없음\n{} 뒤에 다시 해 주세요. (로그: {})\n아직 캡처가 없어요   ·   저장 폴더: {}"))


def test_every_text_on_the_screen_is_in_the_same_style():
    found = list(_texts(ast.parse(APP.read_text(encoding="utf-8"))))
    assert len(found) > 300, "it no longer finds the texts"
    assert [f"{line}: {bad}" for line, text in found for bad in _other_style(text)] == []

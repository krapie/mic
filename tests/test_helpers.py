import dataclasses
import json
from pathlib import Path

from mic import hooks
from mic.config import Config, load_config
from mic.core.textfix import apply_replacements
from mic.vocab import terms_from_paths, workspace_terms


def test_example_config_equals_defaults():
    example = Path(__file__).resolve().parent.parent / "config.example.toml"
    assert dataclasses.asdict(load_config(example)) == dataclasses.asdict(Config())


def test_replacements_whole_word_any_case():
    fixes = {"clod code": "Claude Code", "pie test": "pytest"}
    assert apply_replacements("open Clod Code and run pie test.", fixes) == "open Claude Code and run pytest."
    assert apply_replacements("a pie tester", fixes) == "a pie tester"  # not a whole word
    assert apply_replacements("그냥 문장", {}) == "그냥 문장"


def test_replacements_korean_and_longest_first():
    assert apply_replacements("클로드 코드를 열어", {"클로드 코드": "Claude Code"}) == "Claude Code를 열어"
    assert apply_replacements("a b c", {"a": "x", "a b": "y"}) == "y c"


def test_vocab_terms_prefer_shallow_uncommon_words():
    paths = ["src/mic/daemon.py", "src/mic/keywords.py", "tests/test_keywords.py", "README.md", "docs/tuning.md",
             "vscode/extension.js", "src/mic/index.py", "2024.txt"]
    terms = terms_from_paths(paths, root_name="mic", limit=10)
    assert terms[0] == "mic"
    assert "keywords" in terms and "tuning" in terms and "extension" in terms
    assert "index" not in terms and "src" not in terms and "2024" not in terms
    assert len({t.lower() for t in terms}) == len(terms)


def test_vocab_limit_and_missing_dir(tmp_path):
    assert terms_from_paths([f"pkg/name{i}x.py" for i in range(100)], limit=5).__len__() == 5
    assert workspace_terms(str(tmp_path / "nope")) == []
    (tmp_path / "billing").mkdir()
    (tmp_path / "billing" / "invoice_service.py").write_text("")
    assert "billing" in workspace_terms(str(tmp_path))


def test_hooks_install_is_idempotent_and_keeps_other_hooks():
    mine = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo hi"}]}]}, "model": "x"}
    once = hooks.install(mine)
    assert once["model"] == "x"
    assert once["hooks"]["Stop"][0] == mine["hooks"]["Stop"][0]
    assert hooks.install(once) == once
    assert set(once["hooks"]) == {"Notification", "PostToolUse", "UserPromptSubmit", "Stop"}
    assert once["hooks"]["Notification"][0]["matcher"] == "permission_prompt"
    assert mine["hooks"]["Stop"] == [{"hooks": [{"type": "command", "command": "echo hi"}]}]  # input untouched


def test_hooks_remove_restores_the_original():
    mine = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo hi"}]}]}}
    assert hooks.remove(hooks.install(mine)) == mine
    assert hooks.remove(hooks.install({})) == {}


def test_hooks_save_keeps_backup(tmp_path):
    f = tmp_path / "settings.json"
    f.write_text('{"a": 1}')
    backup = hooks.save(f, hooks.install(hooks.load(f)))
    assert json.loads(backup.read_text()) == {"a": 1}
    assert "mic-hook" in f.read_text()
    assert hooks.save(tmp_path / "new" / "s.json", {}) is None


def test_env_replaces_stt_fields_only_when_set():
    from mic.cli import apply_env

    cfg = Config()
    apply_env(cfg, {"MIC_FASTER_DEVICE": "cuda", "MIC_FASTER_COMPUTE": "float16", "MIC_LANGUAGE": ""})
    assert (cfg.stt.faster_device, cfg.stt.faster_compute) == ("cuda", "float16")
    assert cfg.stt.language == Config().stt.language

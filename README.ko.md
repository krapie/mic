# mic

*[English](./README.md)*

Claude Code를 위한 상시 음성 입력 도구입니다. 마이크를 듣고 있다가 말을 Mac 안에서 Whisper로 글자로
바꿔 Claude Code에 입력하고, 잠시 멈추면 전송합니다. 한국어와 영어를 섞어 말할 수 있습니다.

녹음은 디스크에 저장하지 않고, 음성과 글자는 컴퓨터 밖으로 나가지 않습니다. 인식된 문장은 로그에
남으며 `ui.log_transcripts = false`로 끌 수 있습니다.

## 빠른 시작

Apple Silicon Mac과 [uv](https://docs.astral.sh/uv/)가 필요합니다. 처음 실행할 때 Whisper 모델(약 1.5GB)을
내려받습니다.

```bash
git clone https://github.com/krapie/mic.git ~/Downloads/mic   # 확장의 기본 경로
cd ~/Downloads/mic
uv sync
cp config.example.toml config.toml
cd vscode && npm run package && code --install-extension mic-voice-*.vsix
```

VS Code를 다시 불러온 뒤 Visual Studio Code에 마이크와 손쉬운 사용 권한을 허용하세요. 터미널에서 실행하는
방법은 [docs/setup.md](docs/setup.md)를 보세요.

## 말하는 방법

| 말하기 | 동작 |
|---|---|
| "Hey Claude, ..." | 이어지는 말을 입력하고, 잠시 멈추면 전송 |
| "send" | 바로 전송 |
| "Hey Claude, cancel" | 입력창 지우기 |
| "Hey Claude, stop" / "멈춰" | Claude Code 응답 중단 (Esc) |
| "Hey Claude, mic off" / "음소거" | 마이크 끄기 |
| "Hey Claude, 이전 세션" / "다음 세션" | Claude Code 탭 전환 (VS Code) |
| "Hey Claude, 새 세션" | 새 세션 열기 (VS Code) |
| "Hey Claude, 다음 창" | VS Code 창 전환 |

부르는 말은 "Hey Claude"입니다.

## 문서

자세한 문서는 [docs/](docs/)에 영어로 있습니다. 기여 방법은 [CONTRIBUTING.md](CONTRIBUTING.md), 보안 문제
신고는 [SECURITY.md](SECURITY.md), 라이선스는 [MIT](LICENSE)입니다.

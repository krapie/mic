# Approve by voice

When Claude Code asks for permission, say **"Hey Claude, approve"**, **"always allow"** or **"deny"**.
In Korean: "허용", "항상 허용", "거부".

mic only presses the key while a permission prompt is open, so these words never end up in your chat by
accident. To know that, it needs a few small hooks in `~/.claude/settings.json`. Installing them also makes
the status bar show **approval needed** and **Claude finished**.

[Install the hooks](command:mic.installHooks)

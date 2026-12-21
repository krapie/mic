"""The part of mic that does not touch audio devices, the keyboard or the clock.

Text and timestamps in, actions out: the keyword machine, the utterance segmenter, the pause tuner and the
session that ties them together. The desktop daemon, the VS Code controller and the HTTP service are
adapters around it.
"""

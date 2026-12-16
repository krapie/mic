from voice_claude.injector import parse_lsappinfo_name


def test_parse_both_lsappinfo_styles():
    assert parse_lsappinfo_name('"LSDisplayName"="Visual Studio Code"\n') == "Visual Studio Code"
    assert parse_lsappinfo_name('"Code" ASN:0x0-0xb1ab1a: (in front) \n    bundleID=[ NULL ]') == "Code"
    assert parse_lsappinfo_name("") == ""

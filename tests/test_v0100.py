"""MVP v0.10.0 모바일 이식: 실행 주소 설정."""
from mwonil.app import launch_opts


def test_default_is_this_pc_only():
    assert launch_opts({}) == {"server_name": "127.0.0.1", "server_port": 7860}


def test_lan_https_for_phone():
    o = launch_opts({"MWONIL_HOST": "0.0.0.0", "MWONIL_PORT": "7860", "MWONIL_CERT": "c.crt", "MWONIL_KEY": "c.key"})
    assert o["server_name"] == "0.0.0.0" and o["ssl_certfile"] == "c.crt" and o["ssl_keyfile"] == "c.key"
    assert o["ssl_verify"] is False

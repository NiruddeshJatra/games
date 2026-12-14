from tictactoe import net
from tictactoe.textinput import Field


def test_ok_reply_is_parsed():
    call = net.Call()
    call.finish(200, '{"token": "abc", "username": "rafi"}')
    assert call.done and call.ok and call.data["username"] == "rafi"


def test_game_errors_keep_their_message_and_hint():
    call = net.Call()
    call.finish(400, '{"code": "P0001", "message": "that username is taken", "hint": "username"}')
    assert call.done and not call.ok
    assert call.error == "that username is taken" and call.hint == "username"


def test_other_errors_get_a_friendly_message():
    call = net.Call()
    call.finish(500, '{"code": "XX000", "message": "internal details"}')
    assert call.error == "the server had a problem. try again."
    assert "internal" not in call.error


def test_no_network():
    call = net.Call()
    call.finish(0, "")
    assert call.error == net.OFFLINE and call.hint == "offline"


def test_account_round_trip(tmp_path):
    path = str(tmp_path / "account.json")
    assert net.load_account(path) is None
    net.save_account({"username": "rafi", "token": "t0k"}, path)
    assert net.load_account(path) == {"username": "rafi", "token": "t0k"}
    net.save_account(None, path)
    assert net.load_account(path) is None


def test_damaged_account_file(tmp_path):
    path = tmp_path / "account.json"
    path.write_text('{"username": 5}')
    assert net.load_account(str(path)) is None


def test_fields_keep_only_allowed_characters():
    assert Field("u", (0, 0, 1, 1), "username", 16).clean("ra fi!_9") == "rafi_9"
    assert Field("c", (0, 0, 1, 1), "code", 4).clean("ab1cdo e") == "ABCD"
    assert Field("p", (0, 0, 1, 1), "password", 72).clean("a b!") == "a b!"

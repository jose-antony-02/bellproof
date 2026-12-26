import pytest

from bellproof import phone, qr

from .browser import Browser


@pytest.fixture
def paired(server, laptop):
    laptop.ask("POST", "/api/phone/on", {"address": "127.0.0.2"})
    visitor = Browser(server.phone._server)
    return visitor


def pair(server, visitor, code=None):
    code = code or server.phone.view()["code"]
    status, reply = visitor.ask("POST", "/api/pair", {"code": code, "name": "My phone"})
    if status == 200:
        visitor.token = visitor.ask("GET", "/api/me")[1]["token"]
    return status, reply


def test_it_is_off_until_you_turn_it_on(server, laptop):
    view = laptop.ask("GET", "/api/phone")[1]
    assert (view["on"], view["code"], view["qr"]) == (False, "", [])
    assert laptop.ask("POST", "/api/phone/on", {"address": "0.0.0.0"})[0] == 400
    assert laptop.ask("POST", "/api/phone/on", {"address": "8.8.8.8"})[0] == 400
    assert not server.phone._server


def test_nothing_is_visible_before_pairing(server, paired):
    for path in ("/api/me", "/api/drafts", "/api/phone", "/api/exam"):
        assert paired.ask("GET", path)[0] == 401
    assert paired.open(server.doors.ticket()) == 403  # start links are for the laptop only
    assert pair(server, paired) == (200, {})
    assert paired.ask("GET", "/api/drafts")[0] == 200
    assert paired.ask("GET", "/api/me")[1]["role"] == "phone"


def test_a_code_works_once(server, paired):
    code = server.phone.view()["code"]
    assert pair(server, paired, code)[0] == 200
    assert pair(server, Browser(server.phone._server), code)[0] == 400


def test_guessing_kills_the_code(server, paired):
    code = server.phone.view()["code"]
    wrong = "000000" if code != "000000" else "111111"
    assert [pair(server, paired, wrong)[0] for _ in range(phone.WRONG_TRIES)] == [400] * phone.WRONG_TRIES
    assert pair(server, paired, code)[0] == 400


def test_an_old_code_is_dead(server, paired):
    code = server.phone.view()["code"]
    server.phone._code_ends = 0
    assert pair(server, paired, code)[0] == 400


def test_a_phone_cannot_change_who_gets_in(server, paired):
    pair(server, paired)
    for path in ("on", "off", "code", "forget"):
        assert paired.ask("POST", f"/api/phone/{path}", {})[0] == 403


def test_a_phone_key_does_not_open_the_laptop_door(server, paired):
    pair(server, paired)
    thief = Browser(server)
    thief.cookie = paired.cookie
    assert thief.ask("GET", "/api/me")[0] == 401


def test_other_sites_cannot_pair_or_post(server, paired):
    code = server.phone.view()["code"]
    assert paired.ask("POST", "/api/pair", {"code": code}, Origin="http://evil.example")[0] == 403
    assert paired.ask("GET", "/", Host="evil.example")[0] == 421


def test_forget_and_off_cut_the_phone_off(server, laptop, paired):
    pair(server, paired)
    number = laptop.ask("GET", "/api/phone")[1]["phones"][0]["id"]
    laptop.ask("POST", "/api/phone/forget", {"id": number})
    assert paired.ask("GET", "/api/drafts")[0] == 401
    laptop.ask("POST", "/api/phone/off", {})
    with pytest.raises(OSError):
        paired.ask("GET", "/")


def test_an_open_line_is_cut_when_phone_use_is_turned_off(server, paired):
    import http.client
    pair(server, paired)
    line = http.client.HTTPConnection(paired.address, paired.port, timeout=5)
    headers = {"Host": paired.host, "Cookie": paired.cookie}
    line.request("GET", "/api/drafts", headers=headers)
    assert line.getresponse().read()
    server.phone.off()
    line.request("GET", "/api/drafts", headers=headers)
    assert line.getresponse().status == 503
    line.close()


def test_only_home_and_tailscale_addresses():
    for good in ("192.168.1.4", "10.0.0.8", "172.16.3.2", "100.101.102.103", "127.0.0.1"):
        assert phone.is_private(good)
    for bad in ("8.8.8.8", "0.0.0.0", "100.128.0.1", "::1", "nonsense", ""):
        assert not phone.is_private(bad)


def test_qr_code_has_the_right_shape():
    grid = qr.make("http://192.168.1.4:8750/#/pair/123456")
    assert len(grid) == 29 and all(len(row) == 29 for row in grid)
    assert grid[0][:8] == "11111110" and grid[6][:14:2] == "1111111"
    with pytest.raises(ValueError):
        qr.make("x" * 107)


def test_qr_code_can_be_read_back():
    cv2, np = pytest.importorskip("cv2"), pytest.importorskip("numpy")
    text = "http://192.168.1.4:8750/#/pair/123456"
    picture = np.array([[0 if dot == "1" else 255 for dot in row] for row in qr.make(text)], np.uint8)
    picture = cv2.resize(np.pad(picture, 4, constant_values=255), None, fx=8, fy=8, interpolation=cv2.INTER_NEAREST)
    assert cv2.QRCodeDetector().detectAndDecode(picture)[0] == text


def test_qr_repair_bytes_match_the_standard():
    # The worked example many QR guides use ("HELLO WORLD", version 1, level M).
    data = [32, 91, 11, 120, 209, 114, 220, 77, 67, 64, 236, 17, 236, 17, 236, 17]
    assert qr.repair_bytes(data, 10) == [196, 35, 39, 119, 235, 215, 231, 226, 93, 23]

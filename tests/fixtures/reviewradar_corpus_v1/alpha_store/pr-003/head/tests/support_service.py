from src.service import handle


def test_handle():
    assert handle(3) == 3

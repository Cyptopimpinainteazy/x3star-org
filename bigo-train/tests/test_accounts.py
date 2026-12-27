import pytest

from social import accounts as a
from social import db
from social.security import hash_token

NOW = 1_800_000_000
PW = "correct horse battery"


def test_create_then_authenticate(db_path):
    a.create_account("Ada_01", PW, NOW)
    assert a.authenticate("ADA_01", PW, NOW) is not None
    assert a.authenticate("ada_01", "wrong password x", NOW) is None
    assert a.authenticate("nobody_here", PW, NOW) is None


def test_usernames_are_unique_ignoring_case(db_path):
    a.create_account("ada_01", PW, NOW)
    with pytest.raises(a.UsernameTaken):
        a.create_account("ADA_01", PW, NOW)


def test_eight_failures_lock_the_name_even_for_unknown_accounts(db_path):
    a.create_account("ada_01", PW, NOW)
    for _ in range(8):
        assert a.authenticate("ada_01", "wrong password x", NOW) is None
    with pytest.raises(a.LoginLocked):
        a.authenticate("ada_01", PW, NOW + 1)
    for _ in range(8):
        assert a.authenticate("ghost_user", "wrong password x", NOW) is None
    with pytest.raises(a.LoginLocked):
        a.authenticate("ghost_user", "wrong password x", NOW + 1)


def test_lock_expires_after_900_seconds(db_path):
    a.create_account("ada_01", PW, NOW)
    for _ in range(8):
        a.authenticate("ada_01", "wrong password x", NOW)
    assert a.authenticate("ada_01", PW, NOW + 900) is not None


def test_stale_throttle_rows_are_pruned(db_path):
    a.authenticate("old_name", "wrong password x", NOW)
    a.authenticate("new_name", "wrong password x", NOW + 2000)
    count = db.connect().execute(
        "SELECT COUNT(*) FROM login_throttle WHERE username = 'old_name'"
    ).fetchone()[0]
    assert count == 0


def test_session_round_trip_expiry_and_revocation(db_path):
    acc = a.create_account("ada_01", PW, NOW)
    token = a.create_session(acc, NOW)
    assert a.session_account_id(token, NOW) == acc
    assert a.session_account_id(token, NOW + 14 * 86400) is None
    assert a.session_account_id("tampered", NOW) is None
    assert a.session_account_id(None, NOW) is None
    a.delete_session(token)
    assert a.session_account_id(token, NOW) is None


def test_sessions_store_only_the_hash(db_path):
    acc = a.create_account("ada_01", PW, NOW)
    token = a.create_session(acc, NOW)
    rows = db.connect().execute("SELECT token_hash FROM sessions").fetchall()
    assert [r[0] for r in rows] == [hash_token(token)]


def test_link_claim_issue_replace_and_complete(db_path):
    acc = a.create_account("ada_01", PW, NOW)
    first = a.start_link_claim(acc, "bigo.ada", NOW)
    assert first["code"].startswith("X3-") and first["expires_at"] == NOW + 86400
    second = a.start_link_claim(acc, "bigo.ada", NOW + 5)
    assert second["code"] != first["code"]
    assert a.get_link_claim(acc, NOW + 6)["code"] == second["code"]
    assert a.complete_link(acc, "bigo.ada", second["code"], NOW + 7) is True
    assert a.get_account(acc)["bigo_id"] == "bigo.ada"
    assert a.get_link_claim(acc, NOW + 7) is None


def test_claim_expires_after_24_hours(db_path):
    acc = a.create_account("ada_01", PW, NOW)
    claim = a.start_link_claim(acc, "bigo.ada", NOW)
    assert a.get_link_claim(acc, NOW + 86400) is None
    assert a.complete_link(acc, "bigo.ada", claim["code"], NOW + 86400) is False


def test_second_claim_on_the_same_id_loses_the_race(db_path):
    ada = a.create_account("ada_01", PW, NOW)
    bob = a.create_account("bob_01", PW, NOW)
    ada_claim = a.start_link_claim(ada, "bigo.race", NOW)
    bob_claim = a.start_link_claim(bob, "bigo.race", NOW)  # both pending
    assert a.complete_link(ada, "bigo.race", ada_claim["code"], NOW) is True
    with pytest.raises(a.BigoIdTaken):
        a.complete_link(bob, "bigo.race", bob_claim["code"], NOW)


def test_a_claim_swapped_during_the_check_is_not_linked(db_path):
    acc = a.create_account("ada_01", PW, NOW)
    verified = a.start_link_claim(acc, "bigo.ada", NOW)
    a.start_link_claim(acc, "bigo.other", NOW + 1)  # swapped mid-check
    assert a.complete_link(acc, "bigo.ada", verified["code"], NOW + 2) is False
    assert a.get_account(acc)["bigo_id"] is None


def test_a_stale_code_for_the_same_id_is_not_linked(db_path):
    acc = a.create_account("ada_01", PW, NOW)
    old = a.start_link_claim(acc, "bigo.ada", NOW)
    a.start_link_claim(acc, "bigo.ada", NOW + 1)  # same ID, new code
    assert a.complete_link(acc, "bigo.ada", old["code"], NOW + 2) is False
    assert a.get_account(acc)["bigo_id"] is None


def test_taken_id_cannot_be_claimed_and_linked_account_must_unlink_first(db_path):
    ada = a.create_account("ada_01", PW, NOW)
    bob = a.create_account("bob_01", PW, NOW)
    ada_claim = a.start_link_claim(ada, "bigo.ada", NOW)
    a.complete_link(ada, "bigo.ada", ada_claim["code"], NOW)
    with pytest.raises(a.BigoIdTaken):
        a.start_link_claim(bob, "bigo.ada", NOW)
    with pytest.raises(a.AlreadyLinked):
        a.start_link_claim(ada, "bigo.other", NOW)


def test_remove_link_clears_the_id(db_path):
    acc = a.create_account("ada_01", PW, NOW)
    claim = a.start_link_claim(acc, "bigo.ada", NOW)
    a.complete_link(acc, "bigo.ada", claim["code"], NOW)
    a.remove_link(acc)
    assert a.get_account(acc)["bigo_id"] is None

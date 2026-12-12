"""Fixture with planted issues for detector tests. The key below is a fake value, not a credential."""

import pickle
import sqlite3
import subprocess

import yaml

ANTHROPIC_KEY = "sk-ant-api03-FAKEFIXTUREKEY0000000000"  # planted: fake secret


def load_config(stream):
    return yaml.load(stream)  # planted: unsafe yaml load


def load_cache(blob):
    return pickle.loads(blob)  # planted: unsafe deserialization


def list_dir(path):
    return subprocess.run(f"ls {path}", shell=True, capture_output=True)  # planted: shell=True


def find_user(conn: sqlite3.Connection, uid):
    return conn.execute(f"SELECT * FROM users WHERE id = {uid}").fetchall()  # planted: SQL f-string


def safe_config(stream):
    return yaml.safe_load(stream)  # clean control


def safe_list(path):
    return subprocess.run(["ls", path], capture_output=True)  # clean control

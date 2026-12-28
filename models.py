"""Domain objects. Each record binds the ciphertext to its catalog entry."""

import hashlib
import hmac
import os
from abc import ABC, abstractmethod
from functools import wraps
from cryptography.hazmat.primitives.ciphers.aead import AESGCM, AESCCM, ChaCha20Poly1305


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(password, salt=None):
    require(
        isinstance(password, str) and 8 <= len(password) <= 256,
        "Password must contain 8–256 characters.",
    )
    salt = salt or os.urandom(16)
    return salt + hashlib.scrypt(
        password.encode(), salt=salt, n=32768, r=8, p=1, maxmem=67108864, dklen=32
    )


class Member(ABC):
    def __init__(self, row):
        self.uid, self.name, self.surname, self.__password, self.level, self.token = row

    def matches(self, password):
        return hmac.compare_digest(
            self.__password, digest(password, self.__password[:16])
        )

    @property
    @abstractmethod
    def role(self):
        pass

    def __ge__(self, file):
        return self.level >= file.level


class Secretary(Member):
    role = "secretary"
    _instance = None

    def __new__(cls, row):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance


class Agent(Member):
    role = "agent"


def restricted(role):
    def decorate(method):
        @wraps(method)
        def checked(self, user, **data):
            require(user.role == role, "Operation denied for this role.")
            return method(self, user, **data)

        return checked

    return decorate


class File(ABC):
    def __init__(self, name, address, revision):
        self.name, self.address, self.revision = name, address, revision

    @abstractmethod
    def cipher(self, key):
        pass

    def context(self):
        return f"{self.level}/{self.name}/{self.revision}".encode()

    def encrypt(self, key, text):
        nonce = os.urandom(12)
        return nonce + self.cipher(key).encrypt(nonce, text.encode(), self.context())

    def decrypt(self, key):
        data = self.address.read_bytes()
        return self.cipher(key).decrypt(data[:12], data[12:], self.context()).decode()


class Personnel(File):
    level = 1
    cipher = AESGCM


class Biological(File):
    level = 2
    cipher = ChaCha20Poly1305


class Nuclear(File):
    level = 3
    cipher = AESCCM


TYPES = {kind.__name__: kind for kind in (Personnel, Biological, Nuclear)}

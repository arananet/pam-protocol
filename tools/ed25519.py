"""Pure-Python Ed25519 (RFC 8032), standard library only.

Demo-grade performance, production-grade math. Exists so the PAM
reference flow needs no third-party packages. Points use extended
twisted-Edwards coordinates (Hisil et al.), a = -1.
"""
import hashlib

Q = 2**255 - 19
L = 2**252 + 27742317777372353535851937790883648493
D = (-121665 * pow(121666, Q - 2, Q)) % Q
I = pow(2, (Q - 1) // 4, Q)

def _xrecover(y):
    xx = (y * y - 1) * pow(D * y * y + 1, Q - 2, Q) % Q
    x = pow(xx, (Q + 3) // 8, Q)
    if (x * x - xx) % Q != 0:
        x = (x * I) % Q
    if x % 2 != 0:
        x = Q - x
    return x

_BY = (4 * pow(5, Q - 2, Q)) % Q
_BX = _xrecover(_BY)
B = (_BX, _BY, 1, (_BX * _BY) % Q)          # extended coordinates
_IDENTITY = (0, 1, 1, 0)

def _add(P, R):
    A = ((P[1] - P[0]) * (R[1] - R[0])) % Q
    Bv = ((P[1] + P[0]) * (R[1] + R[0])) % Q
    C = (P[3] * 2 * D * R[3]) % Q
    Dv = (P[2] * 2 * R[2]) % Q
    E, F, G, H = (Bv - A) % Q, (Dv - C) % Q, (Dv + C) % Q, (Bv + A) % Q
    return (E * F % Q, G * H % Q, F * G % Q, E * H % Q)

def _dbl(P):
    A = P[0] * P[0] % Q
    Bv = P[1] * P[1] % Q
    C = 2 * P[2] * P[2] % Q
    Dv = (-A) % Q
    E = ((P[0] + P[1]) ** 2 - A - Bv) % Q
    G = (Dv + Bv) % Q
    F = (G - C) % Q
    H = (Dv - Bv) % Q
    return (E * F % Q, G * H % Q, F * G % Q, E * H % Q)

def _scalarmult(P, e):
    R = _IDENTITY
    while e > 0:
        if e & 1:
            R = _add(R, P)
        P = _dbl(P)
        e >>= 1
    return R

def _encode_point(P):
    zinv = pow(P[2], Q - 2, Q)
    x = P[0] * zinv % Q
    y = P[1] * zinv % Q
    bits = [(y >> i) & 1 for i in range(255)] + [x & 1]
    return bytes(sum(bits[i * 8 + j] << j for j in range(8)) for i in range(32))

def _decode_point(data):
    if len(data) != 32:
        raise ValueError("bad point length")
    y = sum(((data[i] >> j) & 1) << (i * 8 + j) for i in range(32) for j in range(8) if i * 8 + j < 255)
    sign = (data[31] >> 7) & 1
    x = _xrecover(y)
    if (x & 1) != sign:
        x = Q - x
    return (x, y, 1, x * y % Q)

def _hint(m):
    return int.from_bytes(hashlib.sha512(m).digest(), "little")

def public_key(seed32):
    h = hashlib.sha512(seed32).digest()
    a = 2**254 + sum(2**i * ((h[i // 8] >> (i % 8)) & 1) for i in range(3, 254))
    return _encode_point(_scalarmult(B, a))

def sign(seed32, msg):
    h = hashlib.sha512(seed32).digest()
    a = 2**254 + sum(2**i * ((h[i // 8] >> (i % 8)) & 1) for i in range(3, 254))
    prefix = h[32:64]
    A = _encode_point(_scalarmult(B, a))
    r = _hint(prefix + msg) % L
    R = _encode_point(_scalarmult(B, r))
    S = (r + _hint(R + A + msg) * a) % L
    return R + S.to_bytes(32, "little"), A

def verify(pub, msg, sig):
    if len(sig) != 64:
        return False
    R_bytes, S = sig[:32], int.from_bytes(sig[32:], "little")
    if S >= L:
        return False
    try:
        A = _decode_point(pub)
        R = _decode_point(R_bytes)
    except Exception:
        return False
    left = _scalarmult(B, S)
    right = _add(R, _scalarmult(A, _hint(R_bytes + pub + msg) % L))
    return _encode_point(left) == _encode_point(right)

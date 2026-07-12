import numpy as np

C = 1.0


def _clamp_norm(x, eps=1e-6):
    x = np.asarray(x, dtype=np.float64)
    n = np.linalg.norm(x)
    if n >= 1.0:
        x = x / n * (1.0 - eps)
    return np.asarray(x, dtype=np.float32)


def distance(x, y):
    d = np.asarray(x, dtype=np.float64)
    q = np.asarray(y, dtype=np.float64)
    diff = d - q
    nd = np.dot(diff, diff)
    if nd < 1e-12:
        return 0.0
    nx2 = np.dot(d, d)
    ny2 = np.dot(q, q)
    if nx2 >= 1.0 or ny2 >= 1.0:
        return float("inf")
    num = 2.0 * nd
    den = (1.0 - nx2) * (1.0 - ny2)
    return float(np.arccosh(1.0 + num / max(den, 1e-12)))


def mobius_add(x, y):
    x = np.asarray(x, dtype=np.float32)
    y = np.asarray(y, dtype=np.float32)
    x = _clamp_norm(x)
    y = _clamp_norm(y)
    xy = np.dot(x, y)
    nx2 = np.dot(x, x)
    ny2 = np.dot(y, y)
    den = 1.0 + 2.0 * xy + nx2 * ny2
    if den < 1e-12:
        return np.zeros_like(x)
    num_x = (1.0 + 2.0 * xy + ny2) * x
    num_y = (1.0 - nx2) * y
    return _clamp_norm((num_x + num_y) / den)


def exp_map_zero(v):
    v = np.asarray(v, dtype=np.float32)
    n = np.linalg.norm(v)
    if n < 1e-12:
        return np.zeros_like(v)
    return _clamp_norm(v * (np.tanh(n) / n))


def log_map_zero(y):
    y = np.asarray(y, dtype=np.float32)
    y = _clamp_norm(y)
    n = np.linalg.norm(y)
    if n < 1e-12:
        return np.zeros_like(y)
    return y * (np.arctanh(n) / n)


def mobius_add(x, y):
    x = np.asarray(x, dtype=np.float32)
    y = np.asarray(y, dtype=np.float32)
    x = _clamp_norm(x)
    y = _clamp_norm(y)
    xy = np.dot(x, y)
    nx2 = np.dot(x, x)
    ny2 = np.dot(y, y)
    den = 1.0 + 2.0 * xy + nx2 * ny2
    if den < 1e-12:
        return np.zeros_like(x)
    num_x = (1.0 + 2.0 * xy + ny2) * x
    num_y = (1.0 - nx2) * y
    return _clamp_norm((num_x + num_y) / den)


def exp_map(x, v):
    x = np.asarray(x, dtype=np.float32)
    v = np.asarray(v, dtype=np.float32)
    x = _clamp_norm(x)
    nv = np.linalg.norm(v)
    if nv < 1e-12:
        return x.copy()
    lx = 2.0 / (1.0 - np.dot(x, x))
    t = np.tanh(lx * nv / 2.0)
    direction = v / nv
    return mobius_add(x, direction * t)


def log_map(x, y):
    x = np.asarray(x, dtype=np.float32)
    y = np.asarray(y, dtype=np.float32)
    x = _clamp_norm(x)
    y = _clamp_norm(y)
    neg_x = mobius_add(np.zeros_like(x), -x)
    u = mobius_add(neg_x, y)
    nu = np.linalg.norm(u)
    if nu < 1e-12:
        return np.zeros_like(x)
    lx = 2.0 / (1.0 - np.dot(x, x))
    return u * (2.0 * np.arctanh(nu) / (lx * nu))


def gyro_mean(points, max_iter=10, tol=1e-6):
    pts = np.asarray(points, dtype=np.float32)
    if pts.ndim == 1:
        return pts
    mean = pts[0].copy()
    for _ in range(max_iter):
        avg = np.zeros_like(mean)
        for p in pts:
            avg += log_map(mean, p)
        avg /= len(pts)
        navg = np.linalg.norm(avg)
        if navg < tol:
            break
        mean = exp_map(mean, avg)
    return mean

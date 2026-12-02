"""HTTPS 憑證：有些 Windows 10 的根憑證沒更新（Windows 平常是用到才自動下載），
Python 只讀現有清單就會出現 CERTIFICATE_VERIFY_FAILED。
改用 truststore（交給 Windows 自己驗證，會自動補下載根憑證）；不行再加上 certifi 內附的憑證清單。"""
import ssl


def setup():
    try:
        import truststore
        truststore.inject_into_ssl()
        return "truststore"
    except Exception:
        pass
    try:
        import certifi
        base = ssl.create_default_context

        def ctx(*a, **k):
            c = base(*a, **k)
            try:
                c.load_verify_locations(certifi.where())
            except Exception:
                pass
            return c

        ssl._create_default_https_context = ctx
        return "certifi"
    except Exception:
        return "system"

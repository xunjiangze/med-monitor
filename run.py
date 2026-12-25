"""应用入口：python run.py（Owner: A）。

默认监听 127.0.0.1:5000，可通过 MEDICAL_HOST / MEDICAL_PORT 覆盖。
正式演示通过 Nginx 80/443 反向代理访问（见 deploy/nginx.conf）。
"""
import config
from app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(host=config.HOST, port=config.PORT, debug=False, use_reloader=False)

import argparse
import fcntl
import os
import sys
from pathlib import Path

from .config import Config
from .httpd import make_server
from .service import DiscoveryService


def main():
    parser = argparse.ArgumentParser(description="本机 GitSteam 预览与自动发现后台")
    parser.add_argument("--host", default="127.0.0.1", choices=("127.0.0.1", "localhost", "::1"))
    parser.add_argument("--port", type=int, default=4183)
    parser.add_argument("--production", action="store_true",
                        help="仅提供公开内容页与 API，管理请求还需通过本站反向代理的凭据校验")
    args = parser.parse_args()
    config = Config.load()
    config.database_path.parent.mkdir(parents=True, exist_ok=True)
    lock_file = (config.database_path.parent / "discovery.lock").open("a+")
    service, server = None, None
    try:
        owner_key = None
        if args.production:
            directory = os.environ.get("CREDENTIALS_DIRECTORY")
            if not directory:
                raise ValueError("缺少生产服务凭据目录")
            owner_key = (Path(directory) / "atlas-owner").read_bytes().strip()
        try:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("本机采集后台已经运行，请使用现有预览入口。", file=sys.stderr)
            return 1
        service = DiscoveryService(config)
        server = make_server(service, args.host, args.port, owner_key=owner_key)
        service.start(previews=args.production, refresh_stars=True,
                      reminder_accounts=server.accounts if args.production and server.accounts.github.enabled else None)
        host_display = "[::1]" if args.host == "::1" else args.host
        print("GitSteam: http://%s:%s/ （停止服务后周期更新暂停）" % (host_display, server.server_port), flush=True)
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError) as exc:
        # Only local setup failures are reported; network/model exceptions are
        # returned as safe structured job errors and never contain config data.
        print("本机后台启动失败：请检查端口占用、文件权限与静态 JSON 数据。", file=sys.stderr)
        return 1
    finally:
        if server:
            server.server_close()
        if service:
            service.close()
        lock_file.close()


if __name__ == "__main__":
    raise SystemExit(main())

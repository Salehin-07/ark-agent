"""gunicorn settings tuned for a very small machine.

One worker process (a second one would double the memory and the agent's runs live in this process), many threads
(chat streams are long-lived but idle most of the time), no keep-alive connections (they would hold a graceful
shutdown for its full timeout), and heartbeat files in RAM.
"""
import os

bind = f"{os.environ.get('ARK_HOST', '0.0.0.0')}:{os.environ.get('ARK_PORT') or os.environ.get('PORT') or '5000'}"
workers = 1
worker_class = "gthread"
threads = int(os.environ.get("ARK_THREADS") or (8 if os.environ.get("ARK_PROFILE", "low") == "low" else 32))
timeout = 120
graceful_timeout = 10
keepalive = 0
worker_tmp_dir = "/dev/shm" if os.path.isdir("/dev/shm") else None
control_socket_disable = True     # gunicorn 25+: a control socket in $HOME nobody uses, and one more thing to go wrong
accesslog = None
errorlog = "-"
loglevel = os.environ.get("ARK_LOG_LEVEL", "warning")

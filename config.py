"""跨模块共享的配置路径与 profile 约定。"""

import os


def config_dir():
    return os.path.join(os.path.expanduser("~"), ".cp2kflow")


def env_file(gpu=False):
    return os.path.join(config_dir(), "env_gpu.sh" if gpu else "env.sh")

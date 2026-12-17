"""SQL Server 连接串构造：给 checkpointer 与归档层共用。

连接参数统一在 meter_kb/config.py 的 MSSQL 段配置（支持 MSSQL_* 环境变量覆盖）。
"""

from ..config import MSSQL


def mssql_conn_str() -> str:
    # Encrypt=no + TrustServerCertificate=yes：容器/本地自签证书环境下避免握手失败
    return (
        f"DRIVER={{{MSSQL['driver']}}};"
        f"SERVER={MSSQL['server']},{MSSQL['port']};"
        f"DATABASE={MSSQL['database']};"
        f"UID={MSSQL['user']};PWD={MSSQL['password']};"
        f"Encrypt=no;TrustServerCertificate=yes;"
    )

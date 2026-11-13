"""O Spark local do teste e da prova, com teto de memória. Na nuvem quem dá o Spark é o Glue, e este arquivo não vai para lá.

Entrada: a memória do heap do Java (padrão 1 GB) e o número de núcleos (padrão 2).
O que acontece: acha um Java 17 (JAVA_HOME, o java_home do macOS ou o openjdk@17 do Homebrew), fixa o Python dos
trabalhadores no mesmo interpretador do teste, e sobe o Spark em modo local com o heap, o metaspace e a memória direta
limitados. Heap de 1 GB, metaspace de 256 MB e memória direta de 256 MB deixam o Java abaixo de 2 GB, que é o teto pedido
depois que a base inteira carregada na memória travou o Mac em 29/10/2026. A prova mede o pico de verdade
(analises/receita_spark_prova.py).
Saída: a SparkSession, ou RuntimeError quando não há Java.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

CANDIDATOS_JAVA = ("/opt/homebrew/opt/openjdk@17", "/usr/local/opt/openjdk@17", "/usr/lib/jvm/java-17-openjdk-amd64")


def achar_java() -> str | None:
    """A pasta de um Java que roda, ou None."""
    candidatos = [os.environ.get("JAVA_HOME", "")]
    try:
        candidatos.append(subprocess.run(["/usr/libexec/java_home", "-v", "17"], capture_output=True, text=True,
                                         timeout=10, check=False).stdout.strip())
    except (OSError, subprocess.SubprocessError):
        pass
    candidatos += list(CANDIDATOS_JAVA)
    for pasta in candidatos:
        java = Path(pasta) / "bin" / "java" if pasta else None
        if java and java.exists():
            try:
                if subprocess.run([str(java), "-version"], capture_output=True, timeout=30, check=False).returncode == 0:
                    return pasta
            except (OSError, subprocess.SubprocessError):
                continue
    return None


def sessao(memoria: str = "1g", nucleos: int = 2, nome: str = "receita_local"):
    java = achar_java()
    if java is None:
        raise RuntimeError("sem Java 17: no Mac, brew install openjdk@17")
    os.environ["JAVA_HOME"] = java
    os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
    os.environ.setdefault("PYSPARK_DRIVER_PYTHON", sys.executable)
    from pyspark.sql import SparkSession

    return (SparkSession.builder
            .master(f"local[{nucleos}]")
            .appName(nome)
            .config("spark.driver.memory", memoria)
            .config("spark.driver.extraJavaOptions", "-XX:MaxMetaspaceSize=256m -XX:MaxDirectMemorySize=256m")
            .config("spark.python.worker.memory", "256m")
            .config("spark.sql.shuffle.partitions", "4")
            .config("spark.ui.enabled", "false")
            .config("spark.sql.session.timeZone", "UTC")
            .getOrCreate())

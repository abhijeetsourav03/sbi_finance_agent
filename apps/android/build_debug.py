"""Build the standalone Windows beta with JDK 17 and Android 35 command-line tools."""
import os
from pathlib import Path
from secrets import token_hex
import subprocess
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parent
MAIN = ROOT / "app/src/main"
JAVA = MAIN / "java/io/local/upi/collector"
TOOLS = ROOT.parents[1] / ".local-android-tools"
OUT = ROOT / "app/build/outputs/apk/debug"


def run(*args, **kwargs):
    subprocess.run(args, check=True, **kwargs)


def build(work):
    jdk = Path(os.environ["JAVA_HOME"]) / "bin"
    sdk = Path(os.environ.get("ANDROID_HOME", TOOLS))
    android = sdk / "platforms/android-35/android.jar"
    if not android.exists():
        android = sdk / "android-35/android.jar"
    tools = sdk / "build-tools/35.0.0"
    if not tools.exists():
        tools = sdk / "android-15"
    java = jdk / "java.exe"
    javac = jdk / "javac.exe"
    run(javac, "-encoding", "UTF-8", "-d", work, JAVA / "Core.java", ROOT / "tests/CoreTest.java")
    run(java, "-cp", work, "io.local.upi.collector.CoreTest")

    resources = work / "resources.zip"
    unsigned = work / "unsigned.apk"
    aligned = work / "aligned.apk"
    classes = work / "classes"
    classes.mkdir()
    aapt = tools / "aapt2.exe"
    run(aapt, "compile", "--dir", MAIN / "res", "-o", resources)
    run(aapt, "link", "-I", android, "--manifest", MAIN / "AndroidManifest.xml",
        "-o", unsigned, resources)
    run(javac, "-encoding", "UTF-8", "-cp", android, "-d", classes, *JAVA.glob("*.java"))
    run(java, "-cp", tools / "lib/d8.jar", "com.android.tools.r8.D8", "--min-api", "28",
        "--lib", android, "--output", work, *classes.rglob("*.class"))
    with zipfile.ZipFile(unsigned, "a") as apk:
        apk.write(work / "classes.dex", "classes.dex", zipfile.ZIP_DEFLATED)
    run(tools / "zipalign.exe", "4", unsigned, aligned)

    # One-use debug identity. Never read a user's existing keystore.
    key = work / "debug.p12"
    env = dict(os.environ, BETA_PASS=token_hex(24))
    run(jdk / "keytool.exe", "-genkeypair", "-keyalg", "RSA", "-keysize", "2048",
        "-alias", "debug", "-dname", "CN=Local Collector Debug", "-validity", "365",
        "-keystore", key, "-storepass:env", "BETA_PASS", env=env)
    signer = [java, "-jar", tools / "lib/apksigner.jar"]
    signed = work / "app-debug.apk"
    run(*signer, "sign", "--ks", key, "--ks-pass", "env:BETA_PASS", "--out", signed, aligned, env=env)
    run(*signer, "verify", "--verbose", signed)
    run(tools / "zipalign.exe", "-c", "4", signed)
    run(aapt, "dump", "permissions", signed)
    OUT.mkdir(parents=True, exist_ok=True)
    signed.replace(OUT / signed.name)
    print(OUT / signed.name)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=ROOT) as folder:
        build(Path(folder))

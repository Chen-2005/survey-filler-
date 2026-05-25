"""
智能填表助手 - Flask Web 应用

只负责应用组装与路由注册，不包含业务逻辑。
"""

from flask import Flask, g, render_template

from services.survey_service import SurveyService
from services.task_service import TaskService
from utils.request_context import new_request_id, set_request_id, setup_logging
from web.routes import create_blueprint

setup_logging()


def create_app() -> Flask:
    app = Flask(__name__)

    survey_service = SurveyService()
    task_service = TaskService()

    bp = create_blueprint(survey_service, task_service)
    app.register_blueprint(bp)

    @app.before_request
    def _inject_request_id():
        rid = new_request_id()
        g.request_id = rid
        set_request_id(rid)

    @app.route("/")
    def index():
        return render_template("index.html")

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8088, debug=True)

"""通知发送模块。"""

import json
import logging

import requests


def send_msg_to_wechat(
    webhook_url: str, environment: str, content: str, sql: str
) -> None:
    """
    发送 markdown 消息到企业微信机器人。

    Args:
        webhook_url: 企业微信机器人 webhook
        environment: 部署环境
        content: 消息内容
        sql: 相关 SQL
    """
    content += f'\n>{environment}环境：<font color="comment">{sql}</font>'

    headers = {"Content-Type": "application/json"}
    data = {"msgtype": "markdown", "markdown": {"content": content}}

    try:
        response = requests.post(
            webhook_url,
            headers=headers,
            data=json.dumps(data),
            timeout=3,
        )
    except requests.RequestException as err:
        logging.error("send wechat message failed: %s", err)
        return

    if response.status_code != 200:
        logging.error("send wechat message failed: %s", response.text)
        return

    logging.info("send wechat message success")

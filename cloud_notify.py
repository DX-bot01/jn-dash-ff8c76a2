# -*- coding: utf-8 -*-
"""
推送看板图片到手机（多通道）
- PUSH_CHANNEL=wxpusher（推荐，免实名）：需要 Secrets/环境变量 WX_APP_TOKEN + WX_UID
  图片走 jsDelivr CDN（国内可达），消息正文嵌 <img>
- PUSH_CHANNEL=wecom：企业微信群机器人 WEBHOOK_URL
- PUSH_CHANNEL=pushplus：PUSH_TOKEN（需实名）
"""
import os
import json
import urllib.request

REPO = 'DX-bot01/jn-dash-ff8c76a2'
CDN = 'https://cdn.jsdelivr.net/gh/%s@main/docs/intraday/latest.jpg' % REPO


def push_wxpusher(title, content):
    token = os.environ.get('WX_APP_TOKEN')
    uid = os.environ.get('WX_UID')
    if not token or not uid:
        print('未配置 WX_APP_TOKEN / WX_UID，跳过推送')
        return False
    body = {
        'appToken': token, 'summary': title[:99],
        'content': '<h3>%s</h3><img src="%s" style="width:100%%"/><p>%s</p>' % (title, CDN, content),
        'contentType': 3, 'uids': [uid],
    }
    req = urllib.request.Request('https://wxpusher.zjiecode.com/api/send/message',
                                 data=json.dumps(body).encode(),
                                 headers={'Content-Type': 'application/json'})
    r = json.load(urllib.request.urlopen(req, timeout=30))
    ok = r.get('code') == 1000
    print('WxPusher 推送：', r.get('code'), r.get('msg'))
    return ok


def push_wecom(title, content):
    url = os.environ.get('WECOM_WEBHOOK')
    if not url:
        print('未配置 WECOM_WEBHOOK，跳过推送')
        return False
    body = {'msgtype': 'news', 'news': {'articles': [{
        'title': title, 'description': content, 'url': CDN, 'picurl': CDN}]}}
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={'Content-Type': 'application/json'})
    r = json.load(urllib.request.urlopen(req, timeout=30))
    ok = r.get('errcode') == 0
    print('企业微信推送：', r.get('errcode'), r.get('errmsg'))
    return ok


def push_pushplus(title, content):
    token = os.environ.get('PUSH_TOKEN')
    if not token:
        print('未配置 PUSH_TOKEN，跳过推送')
        return False
    data = urllib.parse.urlencode({'token': token, 'title': title, 'content': content,
                                   'template': 'markdown'}).encode()
    req = urllib.request.Request('https://www.pushplus.plus/send', data=data)
    r = json.load(urllib.request.urlopen(req, timeout=30))
    print('PushPlus 推送：', r.get('code'), r.get('msg'))
    return r.get('code') == 200


if __name__ == '__main__':
    import sys
    import urllib.parse  # noqa
    title = sys.argv[1] if len(sys.argv) > 1 else '门店实时跟进'
    content = sys.argv[2] if len(sys.argv) > 2 else ''
    ch = os.environ.get('PUSH_CHANNEL', 'wxpusher')
    fn = {'wxpusher': push_wxpusher, 'wecom': push_wecom, 'pushplus': push_pushplus}[ch]
    sys.exit(0 if fn(title, content) else 1)

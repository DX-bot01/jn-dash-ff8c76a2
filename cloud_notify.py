# -*- coding: utf-8 -*-
"""
推送看板图片到手机（PushPlus → 微信）
- 图片走 jsDelivr CDN（国内可达）：cdn.jsdelivr.net/gh/<owner>/<repo>@main/docs/intraday/latest.jpg
- 需要 GitHub Secrets: PUSH_TOKEN（pushplus.plus 的 token）
"""
import os
import urllib.request
import urllib.parse
import json

REPO = 'DX-bot01/jn-dash-ff8c76a2'
CDN = 'https://cdn.jsdelivr.net/gh/%s@main/docs/intraday/latest.jpg' % REPO


def push(title, content):
    token = os.environ.get('PUSH_TOKEN')
    if not token:
        print('未配置 PUSH_TOKEN，跳过推送')
        return False
    data = urllib.parse.urlencode({
        'token': token, 'title': title, 'content': content,
        'template': 'markdown', 'channel': 'wechat',
    }).encode()
    req = urllib.request.Request('https://www.pushplus.plus/send', data=data)
    r = json.load(urllib.request.urlopen(req, timeout=30))
    print('推送结果：', r.get('code'), r.get('msg'))
    return r.get('code') == 200


if __name__ == '__main__':
    import sys
    title = sys.argv[1] if len(sys.argv) > 1 else '门店实时跟进'
    content = '![实时跟进看板](%s)\n\n%s' % (CDN, sys.argv[2] if len(sys.argv) > 2 else '')
    push(title, content)

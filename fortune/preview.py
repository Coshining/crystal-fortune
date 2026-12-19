import httpx

from .analyzer import Choice, Completion, Message
from .report import Daily, Recommendation


def preview_response(request: httpx.Request) -> httpx.Response:
    # 离线示例复用正常解析、校验和排版流程，不产生外部请求。
    daily = Daily(
        recommendations=[Recommendation(name='白水晶', scene='晨间整理', reason='透明色调适合简洁搭配',
            identity='石英晶体', symbolism='在当代流行水晶文化中常被联想为清晰与专注。',
            wear='搭配素色衬衫，选择短项链。', care='运动前取下，单独收纳。')],
        overview='今天用清晰作为搭配主题。让色彩简单一点。留些时间整理思绪。',
        basis='只展示透明色调与清晰主题的审美联想，未使用新闻或天气。',
        caution='运动时少戴容易磕碰的饰品。', title='给清晨留一点透明感',
        body=('☀️ 今早整理桌面，发现最喜欢的搭配还是素色衬衫和一条细细的白水晶项链。透明的石英晶体在窗边显得很轻盈，和衣领的线条也很合拍。\n\n'
              '在当代流行水晶文化中，白水晶常被联想为清晰与专注。我喜欢把它当作一个小小的提醒：出门前写下今天最想完成的一件事，再从容收好随身物品。\n\n'
              '🌿 如果晚上计划运动，记得提前取下项链，单独放进首饰袋，避免和钥匙碰撞。'),
        tags=['#白水晶', '#晨间日常', '#项链', '#穿搭', '#饰品保养'])
    response = Completion(choices=[Choice(message=Message(role='assistant', content=daily.model_dump_json()))])
    return httpx.Response(200, content=response.model_dump_json())

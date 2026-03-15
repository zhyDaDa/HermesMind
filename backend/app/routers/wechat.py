from fastapi import APIRouter, Query, Request
import os
from app.services.wechat_client import WeChatClient
from typing import Dict, Any

router = APIRouter(prefix="/wechat", tags=["wechat"])


def get_client():
    appid = os.getenv("WX_APPID", "")
    secret = os.getenv("WX_SECRET", "")
    token = os.getenv("WX_TOKEN", "")
    return WeChatClient(appid, secret, token)

@router.get("/token")
def token():
    client = get_client()
    return {"access_token": client.get_token()}

@router.post("/message")
def receive_message(payload: Dict[str, Any]):
    return get_client().receive_json_message(payload)

@router.get("/tokenCertificate")
def token_certificate(signature: str, timestamp: str, nonce: str, echostr: str):
    """微信服务器验证 token 的接口"""
    return get_client().verify_server(signature, timestamp, nonce, echostr)
      
@router.post("/tokenCertificate")
async def message_receive(
    request: Request,
    signature: str = Query(...),
    timestamp: str = Query(...),
    nonce: str = Query(...),
):
    """微信服务器推送消息的接口"""
    raw_body = await request.body()
    return get_client().receive_callback(raw_body, signature, timestamp, nonce)
  
"""
可能的消息类型包括：
- 文本消息
```
ToUserName	开发者微信号
FromUserName	发送方账号（一个OpenID）
CreateTime	消息创建时间 （整型）
MsgType	消息类型，文本为text
Content	文本消息内容
MsgId	消息id，64位整型
```
- 图片消息       
```
ToUserName	开发者微信号
FromUserName	发送方账号（一个OpenID）
CreateTime	消息创建时间 （整型）
MsgType	消息类型，图片为image
PicUrl	图片链接（由系统生成）
MediaId	图片消息媒体id，可以调用获取临时素材接口拉取数据。
MsgId	消息id，64位整型
```
- 语音消息
```
ToUserName	开发者微信号
FromUserName	发送方账号（一个OpenID）
CreateTime	消息创建时间 （整型）
MsgType	语音为voice
MediaId	语音消息媒体id，可以调用获取临时素材接口拉取数据，Format为amr时返回8K采样率amr语音。
Format	语音格式，如amr，speex等
MsgId	消息id，64位整型
```
- 视频消息
```ToUserName	开发者微信号
FromUserName	发送方账号（一个OpenID）
CreateTime	消息创建时间 （整型）
MsgType	视频为video
MediaId	视频消息媒体id，可以调用获取临时素材接口拉取数据。
ThumbMediaId	视频消息缩略图的媒体id，可以调用多媒体文件下载接口拉取数据。
MsgId	消息id，64位整型
```
"""
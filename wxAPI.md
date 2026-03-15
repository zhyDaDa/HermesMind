# 微信接口说明文档

## 获取稳定版接口调用凭据

接口应在服务器端调用，不可在前端（小程序、网页、APP等）直接调用，具体可参考接口调用指南

接口英文名：getStableAccessToken

本接口用于获取获取全局唯一后台接口调用凭据（Access Token），token 有效期为 7200 秒，开发者需要进行妥善保存，使用注意事项请参考此文档。

有两种调用模式:

普通模式，access_token 有效期内重复调用该接口不会更新 access_token，绝大部分场景下使用该模式；
强制刷新模式，会导致上次获取的 access_token 失效，并返回新的 access_token；
此接口和 getAccessToken 互相隔离，且比其更加稳定，推荐使用此接口替代。

如使用云开发，可通过云调用免维护 access_token 调用；
如使用云托管，也可以通过微信令牌/开放接口服务免维护 access_token 调用；

1. 调用方式
HTTPS 调用
POST <https://api.weixin.qq.com/cgi-bin/stable_token>
云调用
本接口不支持云调用
第三方调用
本接口不支持第三方平台调用。

2. 请求参数
查询参数 Query String parameters
无

请求体 Request Payload
参数名 类型 必填 说明
grant_type string 是 填写 client_credential
appid string 是 账号的唯一凭证，即 AppID，点此查看如何获取Appid
secret string 是 唯一凭证密钥，即 AppSecret，点此查看如何获取AppSecret
force_refresh boolean 否 默认使用 false。1. force_refresh = false 时为普通调用模式，access_token 有效期内重复调用该接口不会更新 access_token；2. 当force_refresh = true 时为强制刷新模式，会导致上次获取的 access_token 失效，并返回新的 access_token

3. 返回参数
返回体 Response Payload
参数名 类型 说明
access_token string 获取到的凭证
expires_in number 凭证有效时间，单位：秒。目前是7200秒之内的值。

4. 注意事项
与 getAccessToken 获取的调用凭证完全隔离，互不影响。
该接口仅支持 POST 形式的调用。
该接口调用频率限制为 1 万次 每分钟，每天限制调用 50 万次。
access_token 存储空间至少保留 512 字符。
强制刷新模式每天限用 20 次且需间隔 30 秒。
普通模式下平台会提前 5 分钟更新 access_token。

5. 代码示例
5.1 不强制刷新获取Token（不传递force_refresh，默认值为false）
请求示例

POST <https://api.weixin.qq.com/cgi-bin/stable_token>
{
    "grant_type": "client_credential",
    "appid": "APPID",
    "secret": "APPSECRET"
}
返回示例

{
    "access_token":"ACCESS_TOKEN",
    "expires_in":7200
}

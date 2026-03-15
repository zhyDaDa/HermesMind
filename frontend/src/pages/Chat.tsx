import React from "react";
import axios from "axios";
import Chat, { Bubble, Typing } from "@chatui/core";
import "@chatui/core/dist/index.css";
import { Button, Flex, Splitter, Typography, message } from "antd";
import TextArea from "antd/es/input/TextArea";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { useHistory } from "../hooks/useHistory";
import { ChatMessageModel } from "../models/message";
import { notifyIncomingMessage } from "../services/desktopNotification";
import { playGentleSquareReminder } from "../services/audioReminder";

const { Title } = Typography;

export default function ChatPage() {
  const [messageApi, contextHolder] = message.useMessage();
  const [localMessages, setLocalMessages] = React.useState<ChatMessageModel[]>([]);
  const [chatContext, setChatContext] = React.useState("");
  const [inputText, setInputText] = React.useState("");
  const historyQuery = useHistory();
  const { hasNextPage, isFetchingNextPage, fetchNextPage } = historyQuery;
  const sseClientIdRef = React.useRef(
    `web-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
  );

  const historyMessages = React.useMemo(() => {
    const pages = historyQuery.data?.pages ?? [];
    const orderedPages = [...pages].reverse();
    return orderedPages.flatMap((page) =>
      [...page.items].reverse().map((item) => item.toChatMessage())
    );
  }, [historyQuery.data]);

  const messages = React.useMemo(
    () => [...historyMessages, ...localMessages],
    [historyMessages, localMessages]
  );

  React.useEffect(() => {
    if (!historyQuery.isError) return;
    messageApi.error("历史消息拉取失败，请稍后重试");
    console.error("history fetch error", historyQuery.error);
  }, [historyQuery.error, historyQuery.isError, messageApi]);

  React.useEffect(() => {
    const clientId = encodeURIComponent(sseClientIdRef.current);
    const eventSource = new EventSource(`/api/chat/events?client_id=${clientId}`);

    eventSource.addEventListener("message", (event) => {
      try {
        const payload = JSON.parse(event.data || "{}");
        const text = payload?.content;
        if (!text) return;
        const eventId = payload?.event_id;

        setLocalMessages((prev) => {
          if (eventId && prev.some((item) => item._id === `sse-${eventId}`)) {
            return prev;
          }
          return [...prev, ChatMessageModel.assistantText(text, `sse-${eventId || Date.now()}`)];
        });

        messageApi.info("收到一条新的提醒消息");
        void playGentleSquareReminder();
        if (document.hidden || !document.hasFocus()) {
          notifyIncomingMessage(text, eventId);
        }
      } catch (err) {
        console.error("sse message parse error", err);
      }
    });

    eventSource.onerror = (error) => {
      console.warn("SSE disconnected, browser will retry automatically", error);
    };

    return () => {
      eventSource.close();
    };
  }, [messageApi]);

  const handleRefresh = React.useCallback(async (): Promise<void> => {
    if (!hasNextPage || isFetchingNextPage) return;
    try {
      await fetchNextPage();
    } catch (err) {
      messageApi.error("加载更早消息失败");
      console.error("history refresh error", err);
    }
  }, [fetchNextPage, hasNextPage, isFetchingNextPage, messageApi]);

  async function handleSend(type: string, val: any) {
    if (type !== "text" || !val?.trim()) return;
    const typingId = `typing-${Date.now()}`;

    // append user message
    setLocalMessages((prev) => [
      ...prev,
      ChatMessageModel.userText(val),
      ChatMessageModel.assistantTyping(typingId),
    ]);
    setInputText("");

    try {
      const res = await axios.post("/api/chat", { prompt: val });
      const replyText = res?.data?.reply || String(res?.data || "");

      // replace typing with AI reply
      setLocalMessages((prev) => [
        ...prev.map((msg) =>
          msg._id === typingId
            ? ChatMessageModel.assistantText(replyText, typingId)
            : msg
        ),
      ]);
    } catch (err) {
      setLocalMessages((prev) => [
        ...prev.map((msg) =>
          msg._id === typingId
            ? ChatMessageModel.assistantText("[错误] 无法获取回复", typingId)
            : msg
        ),
      ]);
      messageApi.error("发送消息失败，请检查后端服务");
      console.error("chat send error", err);
    }
  }

  const fetchContext = async () => {
    try {
      const res = await axios.get("/api/chat/chatContext", {
        params: { prompt: inputText },
      });
      const context = res?.data?.context || "无上下文";
      setChatContext(context);
    } catch (err) {
      setChatContext("无法获取上下文");
      messageApi.error("获取上下文失败，请稍后重试");
      console.error("fetch context error", err);
    }
  };

  function renderMessageContent(msg: any) {
    const { type, content } = msg;

    if (type === "typing") {
      return (
        <Bubble>
          <Typing text="输入中" />
        </Bubble>
      );
    }

    return (
      <Bubble>
        <ReactMarkdown remarkPlugins={[remarkGfm]}>
          {content?.text ?? ""}
        </ReactMarkdown>
      </Bubble>
    );
  }

  return (
    <>
      {contextHolder}
      <Splitter>
        <Splitter.Panel style={{ paddingRight: 32 }} defaultSize={600}>
          <Title level={4}>当前的Context</Title>
          <Flex gap={24}>
            <Button onClick={fetchContext} type="primary" style={{ flex: 2 }}>
              获取上下文
            </Button>
            <TextArea
              style={{ flex: 8 }}
              rows={12}
              value={chatContext}
              readOnly
            />
          </Flex>
        </Splitter.Panel>
        <Splitter.Panel>
          <div className="relative h-full w-full overflow-hidden pl-4">
            <Chat
              navbar={{ title: "HermesMind" }}
              locale="zh-CN"
              messages={messages}
              text={inputText}
              loadMoreText={
                hasNextPage ? "下拉加载更早消息" : "没有更多历史消息"
              }
              onInputChange={(value) => setInputText(value)}
              renderMessageContent={renderMessageContent}
              onRefresh={handleRefresh}
              onSend={handleSend}
            />
          </div>
        </Splitter.Panel>
      </Splitter>
    </>
  );
}

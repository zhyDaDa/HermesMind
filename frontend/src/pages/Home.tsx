import { useMemo, useState } from "react";
import axios from "axios";
import { Alert, Button, Space, Typography, message } from "antd";
import {
  ensurePushSubscription,
  getClientId,
  getPushSupportState,
} from "../services/pushClient";
import {
  getDesktopNotificationSupport,
  requestDesktopNotificationPermission,
} from "../services/desktopNotification";
import {
  isAudioReminderEnabled,
  playGentleSquareReminder,
  setAudioReminderEnabled,
  unlockAudioReminder,
} from "../services/audioReminder";

const { Title, Paragraph, Text } = Typography;

export default function Home() {
  const [loading, setLoading] = useState(false);
  const [testLoading, setTestLoading] = useState(false);
  const [desktopLoading, setDesktopLoading] = useState(false);
  const [audioLoading, setAudioLoading] = useState(false);
  const [permission, setPermission] = useState(Notification.permission);
  const [audioEnabled, setAudioEnabled] = useState(isAudioReminderEnabled());
  const support = useMemo(() => getPushSupportState(), []);
  const desktopSupport = useMemo(() => getDesktopNotificationSupport(), []);

  const handleEnableDesktopNotification = async () => {
    try {
      setDesktopLoading(true);
      const current = await requestDesktopNotificationPermission();
      setPermission(current);
      if (current === "granted") {
        message.success("已开启 Edge 桌面提醒");
        return;
      }
      message.warning("桌面提醒权限未授予，请检查 Edge 站点通知权限");
    } catch (err) {
      console.error(err);
      message.error("开启桌面提醒失败");
    } finally {
      setDesktopLoading(false);
    }
  };

  const handleEnablePush = async () => {
    try {
      setLoading(true);
      const result = await ensurePushSubscription();
      setPermission(result.permission);
      if (result.permission !== "granted") {
        message.warning("通知权限未开启，无法接收 AI 主动提醒");
        return;
      }
      message.success("已开启 Web Push，可接收定时任务提醒");
    } catch (err) {
      console.error(err);
      message.error("开启提醒失败，请确认从主屏幕启动并使用 HTTPS");
    } finally {
      setLoading(false);
    }
  };

  const handleSendTestPush = async () => {
    try {
      setTestLoading(true);
      await axios.post("/api/push/test", {
        title: "MyAssistant 测试提醒",
        body: "如果你看到这条通知，说明 iPhone Web Push 配置成功。",
        url: "/chat?from=push&scene=test",
      });
      message.success("已触发测试推送");
    } catch (err) {
      console.error(err);
      message.error("测试推送失败，请先开启提醒并确认后端 VAPID 配置");
    } finally {
      setTestLoading(false);
    }
  };

  const handleToggleAudioReminder = async () => {
    try {
      setAudioLoading(true);
      const next = !audioEnabled;
      setAudioReminderEnabled(next);
      setAudioEnabled(next);
      if (next) {
        await unlockAudioReminder();
        message.success("已开启声音提醒");
      } else {
        message.info("已关闭声音提醒");
      }
    } catch (err) {
      console.error(err);
      message.error("切换声音提醒失败");
    } finally {
      setAudioLoading(false);
    }
  };

  const handlePlayAudioTest = async () => {
    try {
      setAudioLoading(true);
      await unlockAudioReminder();
      const ok = await playGentleSquareReminder();
      if (!ok) {
        message.warning("未播放测试音，请先开启声音提醒并确认页面有交互");
        return;
      }
      message.success("已播放测试提示音");
    } catch (err) {
      console.error(err);
      message.error("播放测试音失败");
    } finally {
      setAudioLoading(false);
    }
  };

  return (
    <div style={{ padding: 16, maxWidth: 760 }}>
      <Title level={2}>MyAssistant</Title>
      <Paragraph>核心功能：日志查看、AI 记忆、聊天、定时任务与主动提醒。</Paragraph>

      <Alert
        type={support.supported ? "success" : "warning"}
        showIcon
        style={{ marginBottom: 16 }}
        message={
          support.supported
            ? "当前环境支持 Web Push"
            : "当前环境不支持 Web Push，请在 iPhone Safari 添加到主屏幕后再试"
        }
      />

      <Alert
        type={desktopSupport.supported ? "success" : "warning"}
        showIcon
        style={{ marginBottom: 16 }}
        message={
          desktopSupport.supported
            ? "当前环境支持 Edge 桌面通知提醒"
            : "当前浏览器不支持 Notifications API"
        }
      />

      <Space direction="vertical" size={12}>
        <Text>设备标识：{getClientId()}</Text>
        <Text>通知权限：{permission}</Text>
        <Text>声音提醒：{audioEnabled ? "已开启" : "已关闭"}</Text>
        <Space>
          <Button onClick={handleToggleAudioReminder} loading={audioLoading}>
            {audioEnabled ? "关闭声音提醒" : "开启声音提醒"}
          </Button>
          <Button onClick={handlePlayAudioTest} loading={audioLoading}>
            播放测试提示音
          </Button>
          <Button
            onClick={handleEnableDesktopNotification}
            loading={desktopLoading}
          >
            开启 Edge 桌面提醒
          </Button>
          <Button type="primary" onClick={handleEnablePush} loading={loading}>
            开启 AI 主动提醒
          </Button>
          <Button onClick={handleSendTestPush} loading={testLoading}>
            发送测试推送
          </Button>
        </Space>
      </Space>
    </div>
  );
}

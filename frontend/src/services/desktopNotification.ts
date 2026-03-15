const APP_NOTIFICATION_TAG = "myassistant-chat-message";

export const getDesktopNotificationSupport = () => {
  return {
    supported: "Notification" in window,
    permission: "Notification" in window ? Notification.permission : "denied",
  };
};

export const requestDesktopNotificationPermission = async (): Promise<NotificationPermission> => {
  if (!("Notification" in window)) {
    return "denied";
  }
  return Notification.requestPermission();
};

export const notifyIncomingMessage = (content: string, eventId?: string) => {
  if (!("Notification" in window)) {
    return;
  }
  if (Notification.permission !== "granted") {
    return;
  }

  const notification = new Notification("MyAssistant 新消息", {
    body: content,
    icon: "/icons/icon-192.svg",
    tag: eventId ? `${APP_NOTIFICATION_TAG}-${eventId}` : APP_NOTIFICATION_TAG,
    renotify: false,
  });

  notification.onclick = () => {
    window.focus();
    if (!window.location.pathname.startsWith("/chat")) {
      window.location.href = "/chat?from=desktop-notification";
    }
    notification.close();
  };
};

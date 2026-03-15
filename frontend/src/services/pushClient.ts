import axios from "axios";

const CLIENT_ID_STORAGE_KEY = "myassistant_client_id";

const getVapidPublicKey = (): string => {
  const key = import.meta.env.VITE_VAPID_PUBLIC_KEY;
  if (!key) {
    throw new Error("Missing VITE_VAPID_PUBLIC_KEY");
  }
  return key;
};

const urlBase64ToUint8Array = (base64String: string): Uint8Array => {
  const padding = "=".repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, "+").replace(/_/g, "/");
  const rawData = window.atob(base64);
  const outputArray = new Uint8Array(rawData.length);

  for (let i = 0; i < rawData.length; i += 1) {
    outputArray[i] = rawData.charCodeAt(i);
  }

  return outputArray;
};

export const getClientId = (): string => {
  const existing = localStorage.getItem(CLIENT_ID_STORAGE_KEY);
  if (existing) {
    return existing;
  }
  const created = `web-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
  localStorage.setItem(CLIENT_ID_STORAGE_KEY, created);
  return created;
};

export const getPushSupportState = () => {
  return {
    supported:
      "serviceWorker" in navigator &&
      "PushManager" in window &&
      "Notification" in window,
  };
};

export const ensurePushSubscription = async (): Promise<{
  permission: NotificationPermission;
  endpoint?: string;
}> => {
  const support = getPushSupportState();
  if (!support.supported) {
    throw new Error("Web Push not supported");
  }

  const permission = await Notification.requestPermission();
  if (permission !== "granted") {
    return { permission };
  }

  const registration = await navigator.serviceWorker.ready;
  let subscription = await registration.pushManager.getSubscription();
  if (!subscription) {
    subscription = await registration.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: urlBase64ToUint8Array(
        getVapidPublicKey()
      ) as unknown as BufferSource,
    });
  }

  await axios.post("/api/push/subscribe", {
    client_id: getClientId(),
    platform: "web",
    permission,
    user_agent: navigator.userAgent,
    subscription,
  });

  return {
    permission,
    endpoint: subscription.endpoint,
  };
};

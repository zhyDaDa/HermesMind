import React from "react";
import ReactDOM from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  BrowserRouter,
  Routes,
  Route,
  useLocation,
  useNavigate,
} from "react-router-dom";
import { Flex, Menu } from "antd";
import type { MenuProps } from "antd";
import {
  HomeOutlined,
  HistoryOutlined,
  DatabaseOutlined,
  MessageOutlined,
  CheckSquareOutlined,
} from "@ant-design/icons";
import Home from "./pages/Home";
import History from "./pages/History";
import AiMemory from "./pages/AiMemory";
import Chat from "./pages/Chat";
import Tasks from "./pages/Tasks";
import "./global.css";

type MenuItem = Required<MenuProps>["items"][number];

const items: MenuItem[] = [
  {
    label: "Home",
    key: "/",
    icon: <HomeOutlined />,
  },
  {
    label: "History",
    key: "/history",
    icon: <HistoryOutlined />,
  },
  {
    label: "Memory",
    key: "/memory",
    icon: <DatabaseOutlined />,
  },
  {
    label: "Chat",
    key: "/chat",
    icon: <MessageOutlined />,
  },
  {
    label: "Tasks",
    key: "/tasks",
    icon: <CheckSquareOutlined />,
  },
];

const AppRoutes: React.FC = () => {
  const navigate = useNavigate();
  const location = useLocation();

  const onClick: MenuProps["onClick"] = (event) => {
    navigate(event.key);
  };

  return (
    <Flex vertical style={{ height: "100vh" }}>
      <Menu
        onClick={onClick}
        selectedKeys={[location.pathname]}
        mode="horizontal"
        items={items}
        style={{ paddingInline: 12 }}
      />
      <main className="flex-1 w-full h-full overflow-hidden p-6">
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/history" element={<History />} />
          <Route path="/memory" element={<AiMemory />} />
          <Route path="/chat" element={<Chat />} />
          <Route path="/tasks" element={<Tasks />} />
        </Routes>
      </main>
    </Flex>
  );
};

const queryClient = new QueryClient();

if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker
      .register("/sw.js")
      .catch((err) => console.error("SW register failed", err));
  });
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </QueryClientProvider>
  </React.StrictMode>,
);

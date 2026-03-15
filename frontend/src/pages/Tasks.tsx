import axios from "axios";
import { useEffect, useMemo, useState } from "react";
import type { Key } from "react";
import {
  Button,
  Flex,
  Table,
  Modal,
  Input,
  message,
  DatePicker,
  TimePicker,
  Tag,
  Typography,
} from "antd";
import type { TableColumnsType, TableProps } from "antd";
import dayjs, { Dayjs } from "dayjs";

const { Title } = Typography;

type TableRowSelection<T extends object = object> =
  TableProps<T>["rowSelection"];

type Task = {
  task_id?: string;
  task_prompt: string;
  run_at?: string;
  run_year: number;
  run_month: number;
  run_day: number;
  run_hour: number;
  run_minute: number;
  status?: string;
};

const toDayjs = (t: Task): Dayjs => {
  return dayjs()
    .year(t.run_year)
    .month(t.run_month - 1)
    .date(t.run_day)
    .hour(t.run_hour)
    .minute(t.run_minute)
    .second(0)
    .millisecond(0);
};

const emptyTask = (): Task => {
  const d = dayjs();
  return {
    task_prompt: "",
    run_year: d.year(),
    run_month: d.month() + 1,
    run_day: d.date(),
    run_hour: d.hour(),
    run_minute: d.minute(),
  };
};

export default function Tasks() {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [selectedRowKeys, setSelectedRowKeys] = useState<Key[]>([]);
  const [loading, setLoading] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<Task>(emptyTask());

  const fetchTasks = async () => {
    try {
      setLoading(true);
      const res = await axios.get("/api/tasks");
      setTasks(res.data.tasks || []);
    } catch {
      message.error("获取任务列表失败");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchTasks();
  }, []);

  const rowSelection: TableRowSelection<Task> = {
    selectedRowKeys,
    onChange: (keys) => setSelectedRowKeys(keys),
    getCheckboxProps: (record) => ({ disabled: !record.task_id }),
  };

  const columns: TableColumnsType<Task> = [
    {
      title: "序号",
      render: (_, _r, idx) => idx + 1,
      width: 70,
    },
    {
      title: "设定时间",
      dataIndex: "run_at",
      render: (_v, r) => {
        if (r.run_at) return dayjs(r.run_at).format("YYYY-MM-DD HH:mm");
        return `${r.run_year}-${String(r.run_month).padStart(2, "0")}-${String(r.run_day).padStart(2, "0")} ${String(r.run_hour).padStart(2, "0")}:${String(r.run_minute).padStart(2, "0")}`;
      },
      width: 200,
    },
    {
      title: "Prompt",
      dataIndex: "task_prompt",
      ellipsis: true,
    },
    {
      title: "状态",
      dataIndex: "status",
      width: 100,
      render: (v) => <Tag color="blue">{v || "pending"}</Tag>,
    },
    {
      title: "操作",
      width: 120,
      render: (_v, r) => (
        <Button type="link" onClick={() => openEdit(r)}>
          编辑
        </Button>
      ),
    },
  ];

  const openNew = () => {
    setEditing(emptyTask());
    setModalOpen(true);
  };

  const openEdit = (t: Task) => {
    setEditing({ ...t });
    setModalOpen(true);
  };

  const handleDateChange = (d: Dayjs | null) => {
    if (!d) return;
    setEditing((prev) => ({
      ...prev,
      run_year: d.year(),
      run_month: d.month() + 1,
      run_day: d.date(),
    }));
  };

  const handleTimeChange = (d: Dayjs | null) => {
    if (!d) return;
    setEditing((prev) => ({
      ...prev,
      run_hour: d.hour(),
      run_minute: d.minute(),
    }));
  };

  const save = async () => {
    if (!editing.task_prompt) {
      message.warning("Prompt 不能为空");
      return;
    }
    setLoading(true);
    const payload = {
      prompt: editing.task_prompt,
      year: editing.run_year,
      month: editing.run_month,
      day: editing.run_day,
      hour: editing.run_hour,
      minute: editing.run_minute,
      platform: "web",
    };
    try {
      if (editing.task_id) {
        await axios.put(`/api/tasks/${editing.task_id}`, payload);
      } else {
        await axios.post("/api/tasks", payload);
      }
      message.success("已保存");
      setModalOpen(false);
      setSelectedRowKeys([]);
      fetchTasks();
    } catch {
      message.error("保存失败");
    } finally {
      setLoading(false);
    }
  };

  const bulkDelete = () => {
    if (selectedRowKeys.length === 0) return message.info("请选择要删除的任务");
    Modal.confirm({
      title: "删除任务",
      content: `确认删除 ${selectedRowKeys.length} 个任务？`,
      okType: "danger",
      onOk: async () => {
        await axios.delete("/api/tasks", { data: { ids: selectedRowKeys } });
        setSelectedRowKeys([]);
        fetchTasks();
      },
    });
  };

  const rows = useMemo(() => tasks, [tasks]);

  return (
    <>
      <Flex gap="middle" vertical className="w-full h-full">
        <Title level={4}>计划任务</Title>
        <Flex align="center" gap="middle" wrap>
          <Button type="primary" onClick={openNew}>
            新增任务
          </Button>
          <Button
            danger
            onClick={bulkDelete}
            disabled={selectedRowKeys.length === 0}
          >
            批量删除
          </Button>
          <Button onClick={fetchTasks}>刷新</Button>
          {selectedRowKeys.length > 0 && (
            <span>已选 {selectedRowKeys.length} 项</span>
          )}
        </Flex>

        <div className="flex-1 overflow-hidden w-full">
          <Table<Task>
            rowSelection={rowSelection}
            columns={columns}
            dataSource={rows}
            loading={loading}
            // pagination={false}
            rowKey={(r, idx) => r.task_id || `tmp-${idx}`}
            scroll={{ y: 55*10 }}
          />
        </div>
      </Flex>

      <Modal
        title={editing.task_id ? "编辑任务" : "新增任务"}
        open={modalOpen}
        onCancel={() => setModalOpen(false)}
        onOk={save}
        okButtonProps={{ loading }}
      >
        <Flex vertical gap="middle">
          <Input.TextArea
            rows={3}
            placeholder="请输入任务 prompt"
            value={editing.task_prompt}
            onChange={(e) =>
              setEditing({ ...editing, task_prompt: e.target.value })
            }
          />
          <div style={{ display: "flex", gap: 12 }}>
            <DatePicker
              value={toDayjs(editing)}
              onChange={handleDateChange}
              style={{ flex: 1 }}
            />
            <TimePicker
              format="HH:mm"
              value={toDayjs(editing)}
              onChange={handleTimeChange}
              style={{ width: 140 }}
            />
          </div>
        </Flex>
      </Modal>
    </>
  );
}

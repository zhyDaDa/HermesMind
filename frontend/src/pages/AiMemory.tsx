// frontend/src/pages/AiMemory.tsx
import axios from "axios";
import React, { useEffect, useState } from "react";
import {
  Button,
  Flex,
  Table,
  Space,
  Modal,
  Input,
  message,
  DatePicker,
  Switch,
  InputNumber,
  Divider,
} from "antd";
import type { TableColumnsType, TableProps } from "antd";
import { Dayjs } from "dayjs";

type TableRowSelection<T extends object = object> =
  TableProps<T>["rowSelection"];

interface MemoryItem {
  id: number;
  key_name: string;
  old_value?: string;
  new_value: string;
  reason?: string;
  created_at: string;
}

const dateFormat = "YYYY-MM-DD HH:mm:ss";

const AiMemory = () => {
  const [items, setItems] = useState<MemoryItem[]>([]);
  const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([]);
  const [loading, setLoading] = useState(false);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [total, setTotal] = useState(0);

  const [showAdd, setShowAdd] = useState(false);
  const [showMeditate, setShowMeditate] = useState(false);
  const [meditatePeriod, setMeditatePeriod] = useState<[Dayjs, Dayjs] | null>(
    null,
  );
  const [meditateLoading, setMeditateLoading] = useState(false);

  // ✅ 新增：Refine 弹窗
  const [showRefine, setShowRefine] = useState(false);
  const [refineLoading, setRefineLoading] = useState(false);
  const [refinePeriod, setRefinePeriod] = useState<[Dayjs, Dayjs] | null>(null);

  // RefineRequest 对应参数
  const [doExpire, setDoExpire] = useState(true);
  const [doMerge, setDoMerge] = useState(true);
  const [doPromote, setDoPromote] = useState(true);
  const [promoteHours, setPromoteHours] = useState<number>(72);
  const [doMeditate, setDoMeditate] = useState(false);
  const [refineDebug, setRefineDebug] = useState(true);

  const [keyName, setKeyName] = useState("");
  const [value, setValue] = useState("");
  const [reason, setReason] = useState("");

  const columns: TableColumnsType<MemoryItem> = [
    {
      title: "Key",
      dataIndex: "key_name",
      width: 120,
      ellipsis: true,
    },
    {
      title: "Value",
      dataIndex: "new_value",
      width: 200,
      ellipsis: true,
    },
    {
      title: "Reason",
      dataIndex: "reason",
      width: 150,
      ellipsis: true,
    },
    {
      title: "Created At",
      dataIndex: "created_at",
      width: 180,
      sorter: (a, b) =>
        new Date(a.created_at).getTime() - new Date(b.created_at).getTime(),
    },
  ];

  const fetchMemory = async (p: number = 1) => {
    try {
      setLoading(true);
      const res = await axios.get("/api/memory", {
        params: { page: p, page_size: pageSize },
      });
      const data = res.data;
      setItems(data.items || []);
      setTotal(data.total || 0);
      setPage(p);
    } catch (err) {
      message.error("Failed to fetch memory");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchMemory(1);
  }, [pageSize]);

  const handleAdd = async () => {
    if (!keyName || !value) {
      message.warning("Key and Value are required");
      return;
    }
    try {
      await axios.post("/api/memory", null, {
        params: { key: keyName, value, reason },
      });
      message.success("Memory added");
      setKeyName("");
      setValue("");
      setReason("");
      setShowAdd(false);
      setSelectedRowKeys([]);
      fetchMemory(1);
    } catch (err) {
      message.error("Failed to add memory");
    }
  };

  const handleDelete = () => {
    if (selectedRowKeys.length === 0) {
      message.warning("Please select items to delete");
      return;
    }

    Modal.confirm({
      title: "Delete Memory",
      content: `Are you sure you want to delete ${selectedRowKeys.length} item(s)?`,
      okText: "Delete",
      okType: "danger",
      cancelText: "Cancel",
      onOk: async () => {
        try {
          setLoading(true);
          await axios.delete("/api/memory", {
            data: { ids: selectedRowKeys.map((k) => parseInt(k.toString())) },
          });
          message.success("Memory deleted");
          setSelectedRowKeys([]);
          fetchMemory(page);
        } catch (err) {
          message.error("Failed to delete memory");
        } finally {
          setLoading(false);
        }
      },
    });
  };

  const rowSelection: TableRowSelection<MemoryItem> = {
    selectedRowKeys,
    onChange: (keys) => setSelectedRowKeys(keys),
  };

  const hasSelected = selectedRowKeys.length > 0;

  const meditate = async () => {
    if (!meditatePeriod || meditatePeriod.length !== 2) {
      message.warning("请选择开始和结束时间");
      return;
    }
    try {
      setMeditateLoading(true);
      const fromIso = meditatePeriod[0].format(dateFormat);
      const toIso = meditatePeriod[1].format(dateFormat);
      const res = await axios.post("/api/memory/meditate", null, {
        params: { fromTime: fromIso, toTime: toIso },
      });
      if (res.data && res.data.ok) {
        message.success("反思完成");
        setShowMeditate(false);
        fetchMemory(1);
      } else {
        message.error(res.data?.error || "Meditation failed");
      }
    } catch (err) {
      message.error("Meditation request failed");
    } finally {
      setMeditateLoading(false);
    }
  };

  // ✅ 新增：Refine 请求
  const refine = async () => {
    // 如果开启 do_meditate，则必须给时间区间（你后端允许可选，但你前端这边帮你约束更稳）
    if (doMeditate) {
      if (!refinePeriod || refinePeriod.length !== 2) {
        message.warning("已开启 meditate，请选择开始和结束时间");
        return;
      }
    }

    const payload: any = {
      do_expire: doExpire,
      do_merge: doMerge,
      do_promote: doPromote,
      promote_hours: promoteHours,
      do_meditate: doMeditate,
      debug: refineDebug,
      fromTime: null,
      toTime: null,
    };

    if (doMeditate && refinePeriod) {
      payload.fromTime = refinePeriod[0].format(dateFormat);
      payload.toTime = refinePeriod[1].format(dateFormat);
    }

    try {
      setRefineLoading(true);
      const res = await axios.post("/api/memory/refine", payload);

      // 后端返回的是 stats，里头有 ok/错误信息
      const data = res.data;
      if (data?.ok === false) {
        message.error("精炼执行失败（请看后端日志）");
      } else {
        message.success("精炼触发成功（请看后端日志输出）");
      }

      setShowRefine(false);
      fetchMemory(1);
    } catch (err) {
      message.error("Refine request failed");
    } finally {
      setRefineLoading(false);
    }
  };

  return (
    <div style={{ padding: 16 }}>
      <h3>AI Memory</h3>

      <Flex gap="middle" vertical>
        <Flex align="center" gap="middle" wrap>
          <Button type="primary" onClick={() => setShowAdd(true)}>
            Add Memory
          </Button>

          <Button onClick={() => setShowMeditate(true)}>反思</Button>

          {/* ✅ 新增按钮：精炼 */}
          <Button onClick={() => setShowRefine(true)}>精炼</Button>

          <Button
            danger
            onClick={handleDelete}
            disabled={!hasSelected}
            loading={loading}
          >
            Delete Selected
          </Button>
          {hasSelected ? (
            <span>Selected {selectedRowKeys.length} items</span>
          ) : null}
        </Flex>

        {showAdd && (
          <Flex
            gap="middle"
            style={{
              border: "1px solid #d9d9d9",
              padding: 12,
              borderRadius: 4,
            }}
          >
            <Input
              placeholder="Key"
              value={keyName}
              onChange={(e) => setKeyName(e.target.value)}
              style={{ width: 150 }}
            />
            <Input
              placeholder="Value"
              value={value}
              onChange={(e) => setValue(e.target.value)}
              style={{ flex: 1 }}
            />
            <Input
              placeholder="Reason (optional)"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              style={{ width: 150 }}
            />
            <Space>
              <Button type="primary" onClick={handleAdd}>
                Save
              </Button>
              <Button onClick={() => setShowAdd(false)}>Cancel</Button>
            </Space>
          </Flex>
        )}

        <Modal
          title="反思（Meditation）"
          open={showMeditate}
          onCancel={() => setShowMeditate(false)}
          onOk={meditate}
          okButtonProps={{ loading: meditateLoading }}
        >
          <div style={{ display: "flex", gap: 12 }}>
            <DatePicker.RangePicker
              showTime
              onChange={(val) => {
                setMeditatePeriod(val as [Dayjs, Dayjs]);
              }}
            />
          </div>
        </Modal>

        {/* ✅ 新增：精炼 Modal */}
        <Modal
          title="记忆精炼（Refine）"
          open={showRefine}
          onCancel={() => setShowRefine(false)}
          onOk={refine}
          okButtonProps={{ loading: refineLoading }}
        >
          <Flex vertical gap={12}>
            <div style={{ display: "flex", justifyContent: "space-between" }}>
              <span>do_expire（标记过期 Schedule）</span>
              <Switch checked={doExpire} onChange={setDoExpire} />
            </div>

            <div style={{ display: "flex", justifyContent: "space-between" }}>
              <span>do_merge（强相似去重合并）</span>
              <Switch checked={doMerge} onChange={setDoMerge} />
            </div>

            <div style={{ display: "flex", justifyContent: "space-between" }}>
              <span>do_promote（过期反刍提升）</span>
              <Switch checked={doPromote} onChange={setDoPromote} />
            </div>

            <div style={{ display: "flex", justifyContent: "space-between" }}>
              <span>promote_hours（仅处理最近 N 小时过期）</span>
              <InputNumber
                min={1}
                max={24 * 30}
                value={promoteHours}
                onChange={(v) => setPromoteHours(Number(v || 72))}
              />
            </div>

            <Divider style={{ margin: "8px 0" }} />

            <div style={{ display: "flex", justifyContent: "space-between" }}>
              <span>do_meditate（精炼后再跑 meditate）</span>
              <Switch
                checked={doMeditate}
                onChange={(v) => {
                  setDoMeditate(v);
                  if (!v) setRefinePeriod(null);
                }}
              />
            </div>

            {doMeditate ? (
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                <div style={{ color: "#666" }}>
                  meditate 时间范围（fromTime/toTime）
                </div>
                <DatePicker.RangePicker
                  showTime
                  onChange={(val) => setRefinePeriod(val as [Dayjs, Dayjs])}
                />
              </div>
            ) : null}

            <Divider style={{ margin: "8px 0" }} />

            <div style={{ display: "flex", justifyContent: "space-between" }}>
              <span>debug（后端打印更多日志）</span>
              <Switch checked={refineDebug} onChange={setRefineDebug} />
            </div>
          </Flex>
        </Modal>

        <Table<MemoryItem>
          rowSelection={rowSelection}
          columns={columns}
          dataSource={items}
          loading={loading}
          pagination={{
            current: page,
            pageSize,
            total,
            onChange: (p, ps) => {
              setPageSize(ps);
              fetchMemory(p);
            },
            showSizeChanger: true,
            pageSizeOptions: ["10", "20", "50", "100"],
          }}
          rowKey="id"
        />
      </Flex>
    </div>
  );
};

export default AiMemory;

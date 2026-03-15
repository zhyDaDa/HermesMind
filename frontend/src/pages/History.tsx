import axios from 'axios'
import { useEffect, useState } from 'react'
import { Button, Flex, Table, Modal, message } from 'antd'
import type { TableColumnsType, TableProps } from 'antd'

type TableRowSelection<T extends object = object> = TableProps<T>['rowSelection']

interface LogItem {
  id: number
  role: string
  content: string
  created_at: string
}

const History = () => {
  const [items, setItems] = useState<LogItem[]>([])
  const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([])
  const [loading, setLoading] = useState(false)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(20)
  const [total, setTotal] = useState(0)

  const columns: TableColumnsType<LogItem> = [
    {
      title: 'Role',
      dataIndex: 'role',
      width: 80,
      filters: [
        { text: 'user', value: 'user' },
        { text: 'assistant', value: 'assistant' },
      ],
      onFilter: (value, record) => record.role === value,
    },
    {
      title: 'Content',
      dataIndex: 'content',
      width: 300,
      ellipsis: true,
    },
    {
      title: 'Created At',
      dataIndex: 'created_at',
      width: 180,
      sorter: (a, b) => new Date(a.created_at).getTime() - new Date(b.created_at).getTime(),
    },
  ]

  const fetchLogs = async (p: number = 1) => {
    try {
      setLoading(true)
      const res = await axios.get('/api/logs', { params: { page: p, page_size: pageSize } })
      const data = res.data
      setItems(data.items || [])
      setTotal(data.total || 0)
      setPage(p)
    } catch (err) {
      message.error('Failed to fetch logs')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    fetchLogs(1)
  }, [pageSize])

  const handleDelete = () => {
    if (selectedRowKeys.length === 0) {
      message.warning('Please select items to delete')
      return
    }

    Modal.confirm({
      title: 'Delete Messages',
      content: `Are you sure you want to delete ${selectedRowKeys.length} item(s)?`,
      okText: 'Delete',
      okType: 'danger',
      cancelText: 'Cancel',
      onOk: async () => {
        try {
          setLoading(true)
          await axios.delete('/api/logs', {
            data: { ids: selectedRowKeys.map(k => parseInt(k.toString())) },
          })
          message.success('Messages deleted')
          setSelectedRowKeys([])
          fetchLogs(page)
        } catch (err) {
          message.error('Failed to delete messages')
        } finally {
          setLoading(false)
        }
      },
    })
  }

  const rowSelection: TableRowSelection<LogItem> = {
    selectedRowKeys,
    onChange: (keys) => setSelectedRowKeys(keys),
  }

  const hasSelected = selectedRowKeys.length > 0

  return (
    <div style={{ padding: 16 }}>
      <h3>Message History</h3>

      <Flex gap="middle" vertical>
        <Flex align="center" gap="middle" wrap>
          <Button danger onClick={handleDelete} disabled={!hasSelected} loading={loading}>
            Delete Selected
          </Button>
          {hasSelected ? <span>Selected {selectedRowKeys.length} items</span> : null}
        </Flex>

        <Table<LogItem>
          rowSelection={rowSelection}
          columns={columns}
          dataSource={items}
          loading={loading}
          pagination={{
            current: page,
            pageSize,
            total,
            onChange: (p, ps) => {
              setPageSize(ps)
              fetchLogs(p)
            },
            showSizeChanger: true,
            pageSizeOptions: ['10', '20', '50', '100'],
          }}
          rowKey="id"
        />
      </Flex>
    </div>
  )
}

export default History

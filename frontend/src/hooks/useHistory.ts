import { useInfiniteQuery } from "@tanstack/react-query";
import axios from "axios";
import { MessageLogModel } from "../models/message";

export const HISTORY_PAGE_SIZE = 20;

type LogListResponse = {
	items: Array<{
		id: number;
		role: string;
		content: string;
		created_at?: string;
	}>;
	page: number;
	page_size: number;
	total: number;
	total_pages: number;
};

type HistoryPage = {
	page: number;
	totalPages: number;
	items: MessageLogModel[];
};

async function fetchHistory(page: number): Promise<HistoryPage> {
	const res = await axios.get<LogListResponse>("/api/logs", {
		params: {
			page,
			page_size: HISTORY_PAGE_SIZE,
		},
	});

	const payload = res.data;
	return {
		page: payload.page,
		totalPages: payload.total_pages,
		items: (payload.items || []).map((item) => new MessageLogModel(item)),
	};
}

export function useHistory() {
	return useInfiniteQuery({
		queryKey: ["chat-history"],
		initialPageParam: 1,
		queryFn: ({ pageParam }) => fetchHistory(pageParam),
		getNextPageParam: (lastPage) => {
			if (lastPage.page >= lastPage.totalPages) return undefined;
			return lastPage.page + 1;
		},
	});
}

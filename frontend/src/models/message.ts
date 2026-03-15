export type MessageType = "text" | "image" | "typing";
export type MessagePosition = "left" | "right";

export class MessageContent {
	text?: string;
	picUrl?: string;

	constructor(params: { text?: string; picUrl?: string }) {
		this.text = params.text;
		this.picUrl = params.picUrl;
	}
}

export class ChatMessageModel {
	_id: string;
	type: MessageType;
	content: MessageContent;
	position: MessagePosition;
	createdAt: number;

	constructor(params: {
		id: string;
		type: MessageType;
		content: MessageContent;
		position: MessagePosition;
		createdAt?: number;
	}) {
		this._id = params.id;
		this.type = params.type;
		this.content = params.content;
		this.position = params.position;
		this.createdAt = params.createdAt ?? Date.now();
	}

	private static createId(prefix: string): string {
		return `${prefix}-${Date.now()}-${Math.floor(Math.random() * 10000)}`;
	}

	static userText(text: string): ChatMessageModel {
		return new ChatMessageModel({
			id: ChatMessageModel.createId("local-user"),
			type: "text",
			content: new MessageContent({ text }),
			position: "right",
			createdAt: Date.now(),
		});
	}

	static assistantText(text: string, id?: string): ChatMessageModel {
		return new ChatMessageModel({
			id: id ?? ChatMessageModel.createId("local-assistant"),
			type: "text",
			content: new MessageContent({ text }),
			position: "left",
			createdAt: Date.now(),
		});
	}

	static assistantTyping(id?: string): ChatMessageModel {
		return new ChatMessageModel({
			id: id ?? ChatMessageModel.createId("local-typing"),
			type: "typing",
			content: new MessageContent({ text: "输入中" }),
			position: "left",
			createdAt: Date.now(),
		});
	}
}

export class MessageLogModel {
	id: number;
	role: string;
	content: string;
	created_at?: string;

	constructor(params: {
		id: number;
		role: string;
		content: string;
		created_at?: string;
	}) {
		this.id = params.id;
		this.role = params.role;
		this.content = params.content;
		this.created_at = params.created_at;
	}

	private parseCreatedAt(): number {
		if (!this.created_at) return Date.now();

		const raw = this.created_at.trim();
		if (!raw) return Date.now();

		if (/z$|[+-]\d{2}:?\d{2}$/i.test(raw)) {
			const ts = Date.parse(raw);
			return Number.isNaN(ts) ? Date.now() : ts;
		}

		const normalized = raw.replace("T", " ");
		const match = normalized.match(
			/^(\d{4})-(\d{2})-(\d{2})\s(\d{2}):(\d{2})(?::(\d{2}))?$/,
		);

		if (!match) {
			const ts = Date.parse(raw);
			return Number.isNaN(ts) ? Date.now() : ts;
		}

		const [, year, month, day, hour, minute, second = "0"] = match;
		return new Date(
			Number(year),
			Number(month) - 1,
			Number(day),
			Number(hour),
			Number(minute),
			Number(second),
		).getTime();
	}

	toChatMessage(): ChatMessageModel {
		const position: MessagePosition = this.role === "user" ? "right" : "left";
		const createdAt = this.parseCreatedAt();

		return new ChatMessageModel({
			id: `log-${this.id}`,
			type: "text",
			content: new MessageContent({ text: this.content || "" }),
			position,
			createdAt,
		});
	}
}

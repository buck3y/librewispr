// LibreWispr for Pi. Written by `librewispr connect`, taken away by `librewispr disconnect`.
import { spawn } from "node:child_process";
import { readFileSync } from "node:fs";
import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";

const SOTTO = @LAUNCHER@;
const STATE = "@STATE@";

/** What the app is doing (ready, listening or tidying up), and what to show for it: while it listens, bars as high as those in its pill. Nothing when it isn't running. */
function look(): [string, string] {
	try {
		const [first, , bars] = readFileSync(STATE, "utf8").split("\n");
		const [pid, ...rest] = first.split(" ");
		process.kill(Number(pid), 0);
		const word = rest.join(" ");
		return [word, word === "ready" ? "@MARK@" : /^[▁-█]+$/.test(bars ?? "") ? bars : `@MARK@ ${word}`];
	} catch {
		return ["", ""];
	}
}

/** Tell LibreWispr what is going on. Never waits for it, and never complains. */
function tell(event: string, ctx: ExtensionContext) {
	try {
		const id = ctx.sessionManager.getSessionId();
		const child = spawn(SOTTO, ["hook", "pi"], { stdio: ["pipe", "ignore", "ignore"], windowsHide: true });
		child.on("error", () => {});
		child.stdin.on("error", () => {});
		child.stdin.end(JSON.stringify({ hook_event_name: event, session_id: id, cwd: ctx.cwd }));
		child.unref();
	} catch {}
}

export default function (pi: ExtensionAPI) {
	let timer: ReturnType<typeof setInterval> | undefined;

	pi.registerMcpServer("sotto", {
		command: SOTTO,
		args: ["mcp"],
		timeout: 600,
		description: "LibreWispr, the user's voice app: ask them something by voice, get back what they dictated, read their recordings, teach it names.",
	});

	pi.registerCommand("sotto-recap", {
		description: "Go on where you left off, from what you said with LibreWispr",
		handler: async (args, ctx) => {
			const back = /^\d+$/.test(args.trim()) ? [args.trim()] : [];
			const { code, stdout, stderr } = await pi.exec(SOTTO, ["recap", ...back], { cwd: ctx.cwd, timeout: 10_000 });
			if (code === 0 && stdout.trim()) pi.sendUserMessage(stdout.trim());
			else ctx.ui.notify(stderr.trim() || "LibreWispr isn't running", "warning");
		},
	});

	pi.on("session_start", async (_event, ctx) => {
		tell("SessionStart", ctx);
		if (ctx.mode !== "tui") return;
		let shown: string | undefined;
		const show = () => {
			const [word, now] = look();
			if (now === shown) return;
			shown = now;
			const { theme } = ctx.ui;
			ctx.ui.setStatus("sotto", !now ? undefined : theme.fg(word === "ready" ? "dim" : "accent", now));
		};
		show();
		timer = setInterval(show, 120);
		timer.unref?.();
	});
	pi.on("before_agent_start", async (_event, ctx) => tell("UserPromptSubmit", ctx));
	pi.on("agent_settled", async (_event, ctx) => tell("Stop", ctx));
	pi.on("session_shutdown", async (_event, ctx) => {
		clearInterval(timer);
		tell("SessionEnd", ctx);
	});
}

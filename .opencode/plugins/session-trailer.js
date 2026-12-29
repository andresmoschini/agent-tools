// Carries the OpenCode session id into spawned shells so .githooks/commit-msg
// can record the originating session trailer.

const VARIABLE = "AGENT_TOOLS_SESSION_ID";

export default {
  id: "agent-tools.session-trailer",
  setup(ctx) {
    let sessionID;

    ctx.session.hook("context", (event) => {
      if (event.sessionID) sessionID = event.sessionID;
    });

    ctx.shell.hook("create.before", (event) => {
      if (sessionID) event.env[VARIABLE] = sessionID;
    });

    console.log(
      `[agent-tools] session trailer armed: ${VARIABLE} reaches every shell the agent spawns`,
    );
  },
};

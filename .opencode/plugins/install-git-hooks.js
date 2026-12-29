// Installs this repository's git hooks on OpenCode session start.
// See CONTRIBUTING.md under "The hooks".

const HOOKS_PATH = ".githooks";

export default {
  id: "agent-tools.git-hooks",
  async setup(ctx) {
    const directory = ctx.location.directory;
    try {
      const child = Bun.spawn(
        ["git", "-C", directory, "config", "--local", "core.hooksPath", HOOKS_PATH],
        {
          stdout: "ignore",
          stderr: "pipe",
        },
      );
      const code = await child.exited;
      if (code !== 0) {
        throw new Error(await new Response(child.stderr).text());
      }
      console.log(
        `[agent-tools] git hooks installed: core.hooksPath=${HOOKS_PATH} in ${directory}`,
      );
    } catch (error) {
      console.warn(
        `[agent-tools] could not set core.hooksPath; commits from this session run no gate.\n` +
          `  ${error}\n  Run: git config --local core.hooksPath ${HOOKS_PATH}`,
      );
    }
  },
};

# colab-cli-win for Windows

Local build based on upstream commit `c8e05b6`. Build with `uv build --wheel`, then install the local wheel with `uv tool install --python 3.13 <wheel-path>`. Run `colab-cli-win version`. Upstream uses the separate command `colab`. This build stores sessions under `~/.config/colab-cli-win` and OAuth credentials under the `colab-cli-win` keyring service.

# Colab CLI

A command-line interface for Google Colab. Provision high-performance CPU, GPU, and TPU runtimes, execute local code, manage remote files, and orchestrate automated cloud pipelines — directly from your terminal.

Designed to support seamless developer productivity, headless automation, and AI agent integrations.

[Demo](https://github.com/user-attachments/assets/656226a9-af13-4fdb-8eda-d7de747336a2)

> [!NOTE]
> **Platform support:** Google upstream lists Linux and macOS. This independently named build targets native Windows.

> [!TIP]
> Looking for in-notebook, interactive agent-assisted coding instead of a terminal workflow? See the [Colab MCP Server](https://github.com/googlecolab/colab-mcp).

---

## Key Features

* **Instant VM Provisioning:** Spin up CPU, GPU (T4, L4, G4, H100, A100), or TPU (v5e1, v6e1) runtimes in seconds.
* **Robust Code Execution:** Run local Python scripts, Jupyter Notebooks (`.ipynb`), or piped `stdin` code; launch interactive REPLs or SSH shells (`colab-cli-win ssh`).
* **Ephemeral Job Runner (`colab-cli-win run`):** Provision a fresh VM, execute a local script with forwarded arguments, retrieve output files, and automatically tear down the runtime in a single command.
* **Activity-Based Liveness:** Sessions stay alive as long as the kernel is active, with the Colab backend automatically maintaining liveness.
* **Seamless Workspace Automation:** Mount Google Drive, authenticate Google Cloud Platform (GCP) credentials, and install dependencies with high-performance `uv` package management.
* **State & Log Archival:** Inspect local session states or export interactive history logs to standard Jupyter Notebooks, Markdown, or structured JSONL.

---

To store diagnostics and session history on another drive, set `log_dir` in
`~/.config/colab-cli-win/settings.json` to an absolute directory path. The CLI
writes `colab.log` and `history/*.jsonl` there. Copy existing history into the
new `history` directory to include it in future log exports.

## Installation

Install the package using `uv` (recommended) or standard `pip`:

```bash
# Using uv (recommended)
uv tool install --python 3.13 .

# Using pip
python -m pip install .
```

### Google Antigravity Plugin

Install the bundled [`colab-operator`](skills/colab-operator/SKILL.md) skill and [Colab MCP Server](https://github.com/googlecolab/colab-mcp) (requires [`uv`](https://docs.astral.sh/uv/)) in [Google Antigravity](https://antigravity.google):

```bash
agy plugin install https://github.com/googlecolab/google-colab-cli
```

---

## Quick Start

Run a CPU-based VM runtime, execute some code, and clean up:

```bash
# 1. Provision a new session
colab-cli-win new

# 2. Execute code from stdin
echo 'print("Hello from Google Colab!")' | colab-cli-win exec

# 3. Stop and release the VM resource
colab-cli-win stop
```

> [!NOTE]
> When only one session is active, you can omit the `-s, --session` option;
> the CLI automatically knows it.


---

## Command Index

Run `colab-cli-win <command> --help` to view specific options, defaults, and detailed help.

### Session Management
| Command | Description |
| --- | --- |
| `colab-cli-win new [-s NAME] [--gpu GPU] [--tpu TPU] [--high-mem]` | Allocate a new CPU, GPU, or TPU VM runtime (optionally high-RAM) |
| `colab-cli-win sessions` | List all active sessions currently active on the backend |
| `colab-cli-win status [-s NAME]` | Display hardware, machine shape, status, and local metadata for active sessions |
| `colab-cli-win restart-kernel [-s NAME]` | Restart the active session's Jupyter kernel |
| `colab-cli-win stop [-s NAME]` | Terminate a session VM and release its resources |
| `colab-cli-win url [-s NAME] [--open]` | Print or open a browser URL connecting to the active session |

### Execution
| Command | Description |
| --- | --- |
| `colab-cli-win run [--gpu GPU] [--tpu TPU] [--high-mem] [--keep] SCRIPT [ARGS...]` | Run a local script on a fresh VM, forwarding arguments, then release it |
| `colab-cli-win exec [-s NAME] [-f FILE] [--output-image PATH]` | Execute Python code from stdin, a local `.py` file, or a `.ipynb` notebook |
| `colab-cli-win repl [-s NAME] [--output-image PATH]` | Start an interactive Python REPL on the VM (exits cleanly on piped EOF) |
| `colab-cli-win ssh [-s NAME] [--proxy-mode] [-i KEY] [--gpu GPU] [--tpu TPU] [--high-mem] [-- CMD ...]` | Open an SSH shell to the runtime over WebSocket, run a one-shot remote command (`-- CMD`), or act as an OpenSSH `ProxyCommand` bridge for IDE remote-dev |

### File Operations
| Command | Description |
| --- | --- |
| `colab-cli-win ls [-s NAME] [PATH]` | List remote files on the VM |
| `colab-cli-win upload [-s NAME] LOCAL REMOTE` | Upload a local file to the VM filesystem |
| `colab-cli-win download [-s NAME] REMOTE LOCAL` | Download a remote file from the VM filesystem |
| `colab-cli-win rm [-s NAME] PATH` | Delete a remote file on the VM filesystem |
| `colab-cli-win edit [-s NAME] PATH` | Edit a remote file in-place using your local `$EDITOR` |

### Automation & Utilities
| Command | Description |
| --- | --- |
| `colab-cli-win auth [-s NAME]` | Authenticate the VM for GCP services (BigQuery, GCS, etc.) |
| `colab-cli-win logout` | Clear local OAuth2 and cached runtime tokens to sign out or switch accounts |
| `colab-cli-win drivemount [-s NAME] [PATH]` | Mount Google Drive on the VM (default: `/content/drive`) |
| `colab-cli-win install [-s NAME] [-r FILE \| PKG...]` | Install packages on the VM using `uv` (falls back to `pip`) |
| `colab-cli-win log [-s NAME] [-n N] [-o FILE]` | View or export session history (`.ipynb`, `.md`, `.txt`, `.jsonl`) |
| `colab-cli-win usage` | Show account compute-unit usage rate and balance |
| `colab-cli-win pay` | Open the Colab subscription page to manage compute units |
| `colab-cli-win version` | Print the installed version of the CLI |
| `colab-cli-win update [--install]` | Check upstream for a newer release; upgrade this build from a local wheel |

### Global Options
* `--auth {oauth2,adc}` — Authentication strategy for the Colab API (default: `oauth2`). To authenticate with Application Default Credentials (`--auth adc`), run:
  ```bash
  gcloud auth application-default login \
      --scopes=openid,https://www.googleapis.com/auth/cloud-platform,https://www.googleapis.com/auth/userinfo.email,https://www.googleapis.com/auth/colaboratory
  ```
* `-c, --client-oauth-config PATH` — Path to public OAuth client credentials configuration (default: `~/.colab-cli-oauth-config.json`).
* `--config PATH` — Path to local session metadata storage (default: `~/.config/colab-cli-win/sessions.json`).
* `--logtostderr` — Direct debug logging output to stderr.

---

## Practical Examples

### Accelerator Training with Checkpoint Retrieval

Provision an A100 GPU, install requirements, run a local training script, retrieve the resulting model weights, and terminate the VM:

```bash
colab-cli-win new -s trainer --gpu A100
colab-cli-win install -s trainer torch transformers
colab-cli-win exec -s trainer -f train.py
colab-cli-win download -s trainer checkpoints/model.bin ./model.bin
colab-cli-win stop -s trainer
```

### Workspace Notebook Execution with Drive Integration

Mount Google Drive, run a local notebook against the VM kernel (outputs are written back into `report_output.ipynb`), export a Markdown log of the execution, and clean up:

```bash
colab-cli-win new -s analysis
colab-cli-win drivemount -s analysis
colab-cli-win exec -s analysis -f report.ipynb
colab-cli-win log -s analysis -o execution_log.md
colab-cli-win stop -s analysis
```

---

## Usage Notes

* **Machine shape:** Use `--high-mem` with `colab-cli-win new`, `colab-cli-win run`, or `colab-cli-win ssh` (when auto-creating a runtime) to request a high-RAM machine shape. Requires Colab Pro or Pro+ entitlement for supported accelerators (CPU, T4, A100, etc.). Single-shape runtimes (G4, L4, H100, v5e1, v6e1) ignore this flag. Machine shape is shown in `colab-cli-win sessions` and `colab-cli-win status`.
* **TTY Requirements:** `colab-cli-win repl` and interactive `colab-cli-win ssh` expect a local TTY. When running inside automated scripts or pipelines, pipe stdin to `colab-cli-win repl` (e.g., `echo "print(1)" | colab-cli-win repl`) to trigger its non-interactive mode, or run one-shot shell commands with `colab-cli-win ssh -s NAME -- CMD` (e.g., `colab-cli-win ssh -s NAME -- ls /content`); pass untrusted values as separate arguments (after `--` where the program accepts it), since a single argument is a remote shell line. `colab-cli-win ssh` needs a local `ssh` client and key, so where it can't work (no client or key, a tool not on the minimal ssh environment's `PATH`, or the runtime's concurrent SSH connections in use), pipe the commands to `colab-cli-win exec` with IPython's `!` prefix (e.g., `echo '!ls /content' | colab-cli-win exec`); each `!` line is its own shell and IPython expands `{expr}` and `$name` in it, so start a multi-line script with `%%bash` and keep untrusted text out of `!` lines.
* **Transparent Code Execution:** When calling `colab-cli-win exec -f file.py`, the CLI reads the file locally and transmits its content to the remote kernel. You do not need to manually upload files before execution.
* **Storage & State Paths:** Session tokens and metadata are stored at `~/.config/colab-cli-win/sessions.json`. Global CLI settings are located at `~/.config/colab-cli-win/settings.json`. These can be customized or isolated via the global `--config` flag.

### Ephemeral Accelerator Jobs

Use `colab-cli-win run` to run a local script on dedicated hardware without manual session lifecycle management. The CLI handles provisioning, script execution, and immediate VM teardown automatically:

```bash
# Run train.py on a T4 GPU and release the VM on completion
colab-cli-win run --gpu T4 train.py
```

### Shebang Execution Support

To execute a local file directly on a remote accelerator, place the `colab-cli-win run` interpreter in the shebang line:

```python
#!/usr/bin/env -S colab-cli-win run --gpu L4 --keep
import torch

print("L4 GPU Available:", torch.cuda.is_available())
print("Device Name:", torch.cuda.get_device_name(0))
```

Make the script executable (`chmod +x script.py`) and run it: `./script.py`. The `--keep` option tells the CLI to preserve the session VM on completion so you can re-execute or inspect logs.

---

## Deep Dive Documentation

For comprehensive architectural overviews and deep-dives into specific CLI sub-systems, refer to the detailed documentation:

* [Session Management Architecture](docs/01_session_management.md)
* [Interactive & Non-Interactive Execution Design](docs/02_execution_and_interactive.md)
* [File Management & Jupyter Contents API](docs/03_file_management.md)
* [Authentication Providers & VM Automation](docs/04_automation_and_utility.md)
* [Ephemeral Job Runner Design](docs/05_run_command.md)

To view interactive walkthroughs of eleven real-world automated scenarios, check out the [Demo Walkthroughs](docs/demos.md).

---

## Contributing

Feedback and contributions are welcome! Please read [`CONTRIBUTING.md`](./CONTRIBUTING.md) for details.

---

## Legal & Privacy

See Colab's [Terms of Service](https://research.google.com/colaboratory/tos_v6.html) and the [Google Privacy Policy](https://policies.google.com/privacy), which apply to usage of this CLI.

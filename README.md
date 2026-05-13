# YupVid Bulk Video Downloader

CLI tool to bulk-download rendered videos from [yupvid.com](https://yupvid.com).

## Features

- **Email/password login** — authenticates via the YupVid API and saves the session for reuse
- **Cookie-based auth** — alternatively pass an existing `newsvideo_session` cookie
- **List projects** — view all projects with render status, language, and dates
- **Bulk download** — download all (or selected) rendered videos concurrently
- **Retry & error handling** — automatic retries on failure, re-authentication on session expiry
- **Progress reporting** — real-time progress bar and summary table via Rich

## Installation

```bash
# Clone the repo
git clone https://github.com/kienztrn/yupvid-downloader.git
cd yupvid-downloader

# Install (requires Python ≥ 3.10)
pip install .
```

Or run directly without installing:

```bash
pip install httpx rich
python -m yupvid_dl.cli --help
```

## Quick Start

### 1. Login & save session

```bash
yupvid-dl login --email you@example.com --password YourPassword
```

This saves the session cookie to `~/.yupvid_session` so subsequent commands
don't need credentials.

### 2. Check account info

```bash
yupvid-dl me
```

### 3. List projects

```bash
# All projects
yupvid-dl list

# Only rendered projects
yupvid-dl list --status rendered
```

### 4. Download videos

```bash
# Download ALL projects
yupvid-dl download -o ./my-videos

# Download specific projects by ID
yupvid-dl download --ids proj_abc123 proj_def456 -o ./my-videos

# Only download rendered projects, 5 concurrent workers
yupvid-dl download --status rendered -w 5 -o ./my-videos

# Pass credentials inline (without prior login)
yupvid-dl download --email you@example.com --password YourPassword -o ./my-videos
```

## CLI Reference

| Command    | Description                         |
|------------|-------------------------------------|
| `login`    | Authenticate and save session       |
| `me`       | Show current user profile           |
| `list`     | List all projects                   |
| `download` | Bulk-download project videos        |

### `download` options

| Flag              | Default        | Description                              |
|-------------------|----------------|------------------------------------------|
| `--ids`           | *(all)*        | Specific project IDs                     |
| `--status`        | *(any)*        | Filter by render status                  |
| `-o, --output`    | `./downloads`  | Output directory                         |
| `-w, --workers`   | `3`            | Concurrent download threads              |
| `--retries`       | `2`            | Retry count per failed download          |
| `--email`         | —              | YupVid email (or use `login` first)      |
| `--password`      | —              | YupVid password                          |
| `--cookie`        | —              | Raw `newsvideo_session` cookie value     |

## Output Format

Videos are saved as MP4 files named `{project_name}_{id_prefix}.mp4` in the
output directory.

## Authentication Flow

1. **Email/password** → `POST /api/auth/login` → receives `newsvideo_session` cookie
2. **Google OAuth** → not supported by this CLI (requires browser)
3. **Saved session** → reads from `~/.yupvid_session` if present

The session cookie is valid for ~30 days.

## API Endpoints Used

| Method | Endpoint                        | Purpose                    |
|--------|---------------------------------|----------------------------|
| POST   | `/api/auth/login`               | Authenticate               |
| GET    | `/api/me`                       | User profile               |
| GET    | `/api/projects`                 | List projects (paginated)  |
| GET    | `/api/projects/{id}`            | Project details            |
| GET    | `/api/projects/download?id=…`   | Download rendered video    |

## License

MIT

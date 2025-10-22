# WebNavigator AI

An AI-powered web automation agent that can navigate websites, interact with web forms, and complete complex tasks using vision-language models and intelligent decision-making.

## Overview

WebNavigator AI is an autonomous web browsing agent that combines:
- **LLM-based decision making** for intelligent navigation and interaction
- **Vision models** for understanding visual webpage elements
- **Playwright automation** for reliable browser control
- **Deterministic search** for finding and navigating to target websites

The agent can understand natural language instructions, navigate web pages, fill out forms, click buttons, and extract information from websites autonomously.

## Features

- 🤖 **Autonomous Navigation**: Agent decides which links to click, buttons to press, and forms to fill
- 👁️ **Vision Understanding**: Uses vision-language models to understand page layouts and identify form elements
- 🔄 **Intelligent Form Handling**: Automatically handles autocomplete dropdowns, modals, and form validation
- 🎯 **Goal-Oriented**: Takes high-level task descriptions and breaks them down into actionable steps
- 🔍 **Smart Search**: Uses domain preferences and entity matching to find the right web pages
- 🛡️ **Error Recovery**: Includes loop detection, retry logic, and graceful error handling

## Prerequisites

- **Python 3.8+** installed on your system
- **Internet connection** for web browsing and API calls
- **(Optional)** Ollama for local LLM inference, or OpenAI API key for cloud models

## Installation

### Option 1: Automatic Setup (Windows)

Simply run the setup script that will create a virtual environment and install all dependencies:

```cmd
setup_and_run.cmd
```

This script will:
1. Check for Python installation
2. Create a virtual environment (`.venv`)
3. Install all required dependencies
4. Install Playwright browsers
5. Run the demo script

### Option 2: Manual Setup

1. **Clone or download this repository**

2. **Create a virtual environment** (recommended):
   ```bash
   python -m venv .venv
   ```

3. **Activate the virtual environment**:
   - Windows: `.venv\Scripts\activate`
   - Linux/Mac: `source .venv/bin/activate`

4. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

5. **Install Playwright browsers**:
   ```bash
   python -m playwright install chromium
   ```

## Configuration

### LLM Provider Setup

WebNavigator AI supports multiple LLM providers:

#### Using Ollama (Local, Free)

1. Install [Ollama](https://ollama.ai/)
2. Pull the required models:
   ```bash
   ollama pull llama3.1:8b-instruct-q4_K_M
   ollama pull qwen2.5vl:7b
   ```

#### Using OpenAI (Cloud)

1. Create a `.env` file in the project root:
   ```
   OPENAI_API_KEY=sk-your-api-key-here
   ```

2. Specify OpenAI as the provider when running (see examples below)

## Usage

### Basic Execution

Run the agent with default settings:

```bash
python voyager_test.py --query "your search query" --goal "your task description"
```

### Command-Line Arguments

| Argument | Description | Default |
|----------|-------------|---------|
| `--query` | Search query to find the target website | `"ups create shipment"` |
| `--goal` | High-level task description | `"Open UPS create-a-shipment..."` |
| `--task` | Detailed step-by-step instructions for the agent | `""` |
| `--entity` | Entity name to look for (auto-extracted if empty) | `""` |
| `--controller-provider` | LLM provider for decision-making (`ollama`/`openai`) | `"ollama"` |
| `--controller-model` | Model name for controller | `"llama3.1:8b-instruct-q4_K_M"` |
| `--vision-provider` | LLM provider for vision tasks | `"ollama"` |
| `--vision-model` | Vision model name | `"qwen2.5vl:7b"` |
| `--no-vision` | Disable vision capabilities | `False` |
| `--prefer-domains` | Comma-separated domains to prefer | `""` |
| `--prefer-tlds` | Comma-separated TLDs to prefer | `""` |
| `--avoid-domains` | Comma-separated domains to avoid | `""` |
| `--headless` | Run browser in headless mode | `False` |
| `--viewport-w` | Browser viewport width | `1280` |
| `--viewport-h` | Browser viewport height | `900` |
| `--steps` | Maximum number of steps | `40` |
| `--slow_mo` | Slow motion delay in milliseconds | `200` |

### Example Usage Scenarios

#### 1. Using Ollama (Local Models)

```bash
python voyager_test.py \
  --query "example website form" \
  --goal "Fill out the contact form" \
  --controller-provider ollama \
  --controller-model llama3.1:8b-instruct-q4_K_M \
  --vision-provider ollama \
  --vision-model qwen2.5vl:7b
```

#### 2. Using OpenAI (Cloud Models)

```bash
python voyager_test.py \
  --query "example website form" \
  --goal "Fill out the contact form" \
  --controller-provider openai \
  --controller-model gpt-4o-mini \
  --vision-provider openai \
  --vision-model gpt-4o-mini
```

#### 3. Headless Mode (No UI)

```bash
python voyager_test.py \
  --query "your query" \
  --goal "your goal" \
  --headless
```

#### 4. Domain Preferences

```bash
python voyager_test.py \
  --query "shipping calculator" \
  --prefer-domains "example.com,test.com" \
  --prefer-tlds "com,org" \
  --avoid-domains "spam.com"
```

## How It Works

### Architecture

1. **Search Phase**: The agent uses DuckDuckGo to search for the target website based on the query and domain preferences.

2. **Navigation Phase**: A controller LLM analyzes the page and decides which actions to take:
   - `CLICK_LINK[index]` - Click on a specific link
   - `CLICK_BUTTON[text]` - Click on a button
   - `TYPE_IN[selector, text]` - Fill form fields
   - `SCROLL[up|down]` - Scroll the page
   - `PRESS[key]` - Press keyboard keys
   - `HALT` - Stop execution when task is complete

3. **Vision Phase** (Optional): When enabled, a vision model analyzes screenshots to identify form fields and UI elements that are difficult to detect via DOM inspection.

4. **Execution Phase**: Playwright executes the chosen actions in a real browser, handling popups, autocomplete, and other dynamic behaviors.

### Key Components

- **`controller_decide()`**: Main decision-making function that analyzes page state and chooses actions
- **`deterministic_search_and_open()`**: Handles web search and result selection
- **`read_screen_with_vlm()`**: Uses vision models to understand page layouts
- **`try_extract_answer()`**: Attempts to extract relevant information from pages

## Troubleshooting

### Common Issues

1. **"Python is not installed or not in PATH"**
   - Install Python 3.8+ from [python.org](https://www.python.org/)
   - Make sure to check "Add Python to PATH" during installation

2. **"Failed to install dependencies"**
   - Try updating pip: `python -m pip install --upgrade pip`
   - Install packages one by one to identify the problematic one

3. **"Playwright browsers not found"**
   - Run: `python -m playwright install chromium`

4. **"OPENAI_API_KEY not set"**
   - Create a `.env` file with your API key, or
   - Use Ollama instead: `--controller-provider ollama`

5. **Agent gets stuck in loops**
   - The agent has built-in loop detection that triggers after 3 repeated actions
   - Try increasing `--steps` or providing more detailed `--task` instructions

6. **Vision model fails**
   - Disable vision with `--no-vision` flag
   - Check that Ollama is running (for local models)
   - Verify API key is correct (for OpenAI)

## Project Structure

```
web_navigator_ai/
├── voyager_test.py         # Main agent script
├── requirements.txt        # Python dependencies
├── setup_and_run.cmd      # Automated setup script (Windows)
├── run_ups_demo.cmd       # Demo execution script
├── .env                   # API keys (create this file)
├── .venv/                 # Virtual environment (auto-created)
└── README.md              # This file
```

## Dependencies

Core dependencies (see `requirements.txt` for full list):
- `langgraph` - Agent orchestration
- `langchain` - LLM framework
- `langchain-ollama` - Ollama integration
- `langchain-openai` - OpenAI integration
- `playwright` - Browser automation
- `pillow` - Image processing
- `rich` - Terminal formatting

## Performance Tips

1. **Use smaller models for faster execution**: `llama3.1:8b` vs larger models
2. **Disable vision if not needed**: `--no-vision` significantly speeds up execution
3. **Use headless mode**: `--headless` reduces resource usage
4. **Reduce slow_mo**: Lower `--slow_mo` for faster execution (may affect reliability)

## Security & Privacy

- The agent executes real browser actions on real websites
- Be cautious when providing credentials or sensitive information
- Use `.env` file for API keys (included in `.gitignore`)
- Review the `--task` parameter carefully before execution
- Consider running in a sandboxed environment for sensitive tasks

## License

This project is provided as-is for educational and research purposes.

## Contributing

Contributions are welcome! Areas for improvement:
- Additional LLM provider support (Anthropic, Cohere, etc.)
- Better form field detection strategies
- Enhanced error recovery mechanisms
- Support for CAPTCHA solving
- Multi-page task orchestration

## Acknowledgments

Built with:
- [LangChain](https://github.com/langchain-ai/langchain) for LLM orchestration
- [Playwright](https://playwright.dev/) for browser automation
- [Ollama](https://ollama.ai/) for local LLM inference
- [OpenAI](https://openai.com/) for cloud-based models

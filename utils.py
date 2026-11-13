import re, yaml, base64, sys, subprocess, os, yaml, time, json
from typing import List, Tuple, Optional, Union
from pathlib import Path

import boto3
import markdown
from IPython.display import HTML

bedrock_runtime = boto3.client(
    service_name='bedrock-runtime',
    region_name='us-east-1'
)
s3_client = boto3.client('s3')


def markdown_2_html(md: str):
    return HTML(markdown.markdown(md,
                extensions=['tables', 'meta',
                            'fenced_code',
                            'codehilite']))


def extract_markdown_images(markdown: str) -> List[Tuple[str, str]]:
    """
    Extract all markdown images from text.

    Args:
        markdown: String containing markdown content

    Returns:
        List of tuples (alt_text, url) for each image found
    """
    matches = re.findall(r'!\[([^\]]*)\]\(([^\)]+)\)', markdown)
    return matches


def test_extract_markdown_images():
    sample_text = """
    Here's an image: ![A cat](https://example.com/cat.jpg)
    And another: ![Dog photo](https://example.com/dog.png)
    ![](https://example.com/no-alt.gif)
    Regular link [not an image](https://example.com)
    """
    images = extract_markdown_images(sample_text)
    assert images == [("A cat", "https://example.com/cat.jpg"),
                      ("Dog photo", "https://example.com/dog.png"),
                      ("", "https://example.com/no-alt.gif")]


def save_image_to_s3(image_bytes, bucket_name, object_key):
    """
    Upload image to S3 (bucket remains private)
    """
    s3_client.put_object(
        Bucket=bucket_name,
        Key=object_key,
        Body=image_bytes,
        ContentType='image/png'
        # No ACL needed - CloudFront will access via OAI
    )
    print(f"Wrote {len(image_bytes):,} bytes to s3://{bucket_name}/{object_key}")


def shorten_long_strs(x, max_str_len: int = 50):
    """
    Input is a JSON object. Useful for debugging to remove base64 encoded
    images.
    """
    if isinstance(x, list):
        return [shorten_long_strs(y) for y in x]
    elif isinstance(x, dict):
        return {k: shorten_long_strs(v) for k, v in x.items()}
    elif isinstance(x, str):
        if len(x) > max_str_len:
            return f"{x[:max_str_len]} ... [{len(x) - max_str_len} more]"
        else:
            return x
    else:
        return x


def generate_stub_request_body(system_prompt: str) -> dict:
    return {
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": 2048,
            "system": system_prompt,
            "messages": [{
                "role": "user",
                "content": []
            }]
        }


def invoke_model(model_id: str, request_body) -> str:
    response = bedrock_runtime.invoke_model(
        modelId=model_id,
        contentType="application/json",
        body=json.dumps(request_body)
    )
    resp_body = json.loads(response["body"].read())
    text_output = "".join(x["text"] for x in resp_body['content'])
    return text_output


def user_mesg_2_content_blocks(message: str) -> List:
    return [{
        "type": "text",
        "text": message
    }]


def add_content_blocks(request_body: dict, content_blocks: list):
    request_body["messages"][0]["content"].extend(content_blocks)


def add_user_mesg(request_body: dict, message: str):
    add_content_blocks(request_body, user_mesg_2_content_blocks(message))


def plot_files_2_content_blocks(plot_files: List[Path]) -> List:
    """
    Return a list of content blocks that can be added to 
    request_body["messages"][0]["content"]
    """
    encoded_images = [encode_image(plot_file) for plot_file in plot_files]
    if len(encoded_images) > 0:
        print(f"adding {len(encoded_images):,} images to the messages")
    return [
        {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": media_type,
                "data": image_base64
            }
        }
        for image_base64, media_type in encoded_images]


def add_plot_files(request_body: dict, plot_files: List[Path]):
    add_content_blocks(request_body, plot_files_2_content_blocks(plot_files))


class ForcedLiteralDumper(yaml.Dumper):
    """
    Custom YAML dumper that forces multi-line strings to use literal style.
    """
    
    def write_line_break(self, data=None):
        super().write_line_break(data)

    def choose_scalar_style(self):
        if self.event.value and "\n" in self.event.value:
            # Force literal style for multi-line strings
            return "|"
        return super().choose_scalar_style()


def repr_str(dumper, data):
    """
    Custom representation for strings in YAML.
    """
    assert isinstance(data, str)
    if "\n" in data:
        return dumper.represent_scalar('tag:yaml.org,2002:str',
                                       data, style='|')
    else:
        return dumper.represent_scalar('tag:yaml.org,2002:str', data)


def repr_list(dumper, data):
    """
    Custom representation for lists in YAML.
    """
    assert isinstance(data, list)
    if all(isinstance(x, (int, float)) for x in data):
        return dumper.represent_sequence("tag:yaml.org,2002:seq",
                                         data, flow_style=True)
    else:
        return dumper.represent_sequence("tag:yaml.org,2002:seq",
                                         data, flow_style=False)


ForcedLiteralDumper.add_representer(str, repr_str)
ForcedLiteralDumper.add_representer(list, repr_list)


def yaml_dump(obj) -> str:
    """
    Custom version of yaml.dump that uses ForcedLiteralDumper.
    """
    return yaml.dump(obj, Dumper=ForcedLiteralDumper,
                     default_flow_style=False, width=float('inf')).strip()


def run_python_code(code_string: str, extra_env: Optional[dict] = None):
    """
    Runs a string of Python code in a new process and captures stdout/stderr.

    The code is written to a temporary file and executed via the Python
    interpreter to avoid command injection risks from passing code via -c.
    `extra_env` is merged into the child's environment (e.g. PLOTS_DIR).
    """
    import tempfile

    start_time = time.time()
    tmp_path = None
    try:
        # mkstemp creates the file with mode 0600 (owner-only read/write)
        fd, tmp_path = tempfile.mkstemp(suffix=".py")
        try:
            os.write(fd, code_string.encode("utf-8"))
        finally:
            os.close(fd)

        command = [sys.executable, tmp_path]  # nosec: intentional code execution
        # Security note: This function intentionally executes LLM-generated Python
        # code in a subprocess. The code is written to a temp file (no shell=True,
        # no string interpolation). This is the core functionality of the research
        # agent — it generates and runs COPASI simulation code.
        result = subprocess.run(  # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
            command,
            capture_output=True,
            text=True,
            check=True,
            shell=False,
            env={**os.environ, **(extra_env or {})},
        )
        return result.stdout, result.stderr, "", time.time() - start_time
    except subprocess.CalledProcessError as e:
        return (e.stdout, e.stderr,
                f"Process failed with exit code {e.returncode}", time.time() - start_time)
    except Exception as e:
        return "", "", str(e), time.time() - start_time
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)


def remove_image(obj):
    """Copy of obj with image payloads ("data" base64 or "bytes") elided."""
    if isinstance(obj, dict):
        return {
            k: "elided" if k in ("data", "bytes") else remove_image(v)
            for k, v in obj.items()
        }
    elif isinstance(obj, list):
        return [remove_image(x) for x in obj]
    else:
        return obj


def load_image(path: Union[str, Path]) -> bytes:
    return Path(path).read_bytes()


MEDIA_TYPES = {
    "jpg": 'image/jpeg',
    "jpeg": 'image/jpeg',
    "png": 'image/png',
    "gif": 'image/gif',
    "webp": 'image/webp'
}


def encode_image(path_or_bytes: Union[Path, str, bytes],
                 URL: Optional[str] = None) -> Tuple[bytes, str]:
    """
    Return the base64-encoded contents plus the media type.
    """
    if isinstance(path_or_bytes, bytes):
        image_bytes = path_or_bytes
        assert URL, "Need a URL if we don't have a path"
        file_ext = URL.split(".")[-1]
    elif isinstance(path_or_bytes, (str, Path)):
        image_bytes = Path(path_or_bytes).read_bytes()
        file_ext = str(path_or_bytes).split(".")[-1]
    else:
        raise Exception(f"Unexpected type: {type(path_or_bytes)}")
    image_base64 = base64.b64encode(image_bytes).decode('utf-8')
    media_type = MEDIA_TYPES.get(file_ext, 'image/jpeg')
    return image_base64, media_type


def encode_image_from_URL(URL: str) -> Optional[Tuple[bytes, str]]:
    """
    Return None if we couldn't load the image from the URL.
    """
    try:
        buf: bytes = load_image(URL)
    except Exception as ex:
        print(f"Failed to load image from {URL}: {ex}")
        return None
    return encode_image(buf, URL)


def load_prompt(prompt_id: str, **kwargs):
    templates = load_yaml(Path.cwd() / "prompts.yaml")
    template = templates[prompt_id]
    return template.format(**kwargs) if kwargs else template


def load_example_code(analysis_type: str, **kwargs):
    templates = load_yaml(Path.cwd() / "example-code.yaml")
    template = templates[analysis_type]
    return template.format(**kwargs) if kwargs else template


def load_yaml(path: Path):
    return yaml.safe_load(path.read_text())


def print_multiline(prefix: str, contents: str):
    """
    Print contents line by line, prefixing each line with prefix.
    """
    try:
        if contents is None:
            print(f"{prefix}None")
        else:
            for line in contents.split("\n"):
                print(f"{prefix}{line}")
    except Exception as ex:  # pylint: disable=broad-except
        print(ex)


def strip(s):
    """
    Safe version of str.strip()
    
    >>> strip(None) == None
    s: Caught 'NoneType' object has no attribute 'strip'
    True

    >>> strip(42)
    s: Caught 'int' object has no attribute 'strip'
    42

    >>> strip(" hello ")
    'hello'

    >>> strip("\thello")
    'hello'
    """
    try:
        return s.strip()
    except Exception as ex:  # pylint: disable=broad-except
        print(f"s: Caught {ex}")
        return s


def extract_code_blocks(text: str) -> List[dict]:
    """
    Given the response from an LLM inference, extract
    and return the strings enclosed by ```...```
    """
    pattern = r'```([a-zA-Z0-9_-]*)\n(.*?)```'
    matches = re.findall(pattern, text, re.DOTALL)
    rv = [dict(type=strip(pair[0]), contents=strip(pair[1]))
          for pair in matches]
    return rv


def extract_result_block(text: str) -> str:
    code_blocks = extract_code_blocks(text)
    result_blocks = [block for block in code_blocks if block["type"] == "result"]
    if len(result_blocks) == 1:
        return result_blocks[0]["contents"]
    else:
        print("Warning, failed to find a single 'result' block")
        return None
import hashlib
from getpass import getpass
from qcloud_cos import CosConfig, CosS3Client

def main():
    config = CosConfig(
        Region="ap-shanghai",
        SecretId=getpass("请输入SecretId：").strip(),
        SecretKey=getpass("请输入SecretKey：").strip(),
        Scheme="https"
    )
    client = CosS3Client(config)
    bucket = "autoflow-reports-1362298007"
    data = b"AutoFlow COS storage test"
    digest = hashlib.sha256(data).hexdigest()
    key = f"test/{digest}.txt"

    print("1. 开始上传测试文件")
    client.put_object(
        Bucket=bucket,
        Body=data,
        Key=key,
        ContentType="text/plain"
    )
    print("上传成功")

    print("2. 查询文件元数据")
    metadata = client.head_object(Bucket=bucket, Key=key)
    print("文件大小：", metadata["Content-Length"])
    assert int(metadata["Content-Length"]) == len(data)

    print("3. 下载测试文件")
    response = client.get_object(Bucket=bucket, Key=key)
    stream = response["Body"].get_raw_stream()
    try:
        downloaded = stream.read()
    finally:
        stream.close()
    print("下载成功")

    print("4. SHA256完整性校验")
    assert hashlib.sha256(downloaded).hexdigest() == digest
    print("完整性校验通过")
    print("COS连通性测试全部通过")

if __name__ == "__main__":
    main()
"""Read actual ZIP output with limits, without trusting declared expansion sizes."""
import binascii
import struct
import zipfile
import zlib
from .domain import ValidationError

BLOCK=64*1024


def iter_member(z,info,limit):
    """Stream a stored/DEFLATE member, checking real size, EOF and CRC."""
    if isinstance(info,str):
        info=z.getinfo(info)
    if info.flag_bits & 1 or info.compress_type not in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED):
        raise ValidationError("仅支持未加密的 STORE/DEFLATE ZIP")
    if info.file_size>limit or info.file_size<0 or info.compress_size<0:
        raise ValidationError("ZIP 文件超出解压大小限制")
    try:
        source=z.fp
        source.seek(info.header_offset)
        header=source.read(30)
        if len(header)!=30:
            raise ValidationError("ZIP 本地文件头不完整")
        values=struct.unpack("<4s5H3I2H",header)
        if values[0]!=b"PK\x03\x04" or values[2]!=info.flag_bits or values[3]!=info.compress_type:
            raise ValidationError("ZIP 本地文件头与目录不一致")
        name=source.read(values[9])
        local=name.decode("utf-8" if info.flag_bits & 0x800 else "cp437")
        if local!=info.orig_filename or len(source.read(values[10]))!=values[10]:
            raise ValidationError("ZIP 文件名或扩展字段无效")
        if not info.flag_bits & 8 and (values[6]!=info.CRC or values[7]!=info.compress_size or values[8]!=info.file_size):
            raise ValidationError("ZIP 长度/CRC 声明不一致")
        decoder=zlib.decompressobj(-15) if info.compress_type==zipfile.ZIP_DEFLATED else None
        remaining=info.compress_size
        total,crc=0,0
        while remaining:
            chunk=source.read(min(BLOCK,remaining))
            if not chunk:
                raise ValidationError("ZIP 压缩数据被截断")
            remaining-=len(chunk)
            pending=chunk
            while pending:
                output=decoder.decompress(pending,min(BLOCK,limit-total+1)) if decoder else pending
                total+=len(output)
                if total>limit:
                    raise ValidationError("ZIP 实际解压数据超过限制")
                crc=binascii.crc32(output,crc)
                yield output
                if decoder:
                    if decoder.unused_data:
                        raise ValidationError("ZIP 压缩数据含多余内容")
                    pending=decoder.unconsumed_tail
                else:
                    pending=b""
        if decoder and not decoder.eof or total!=info.file_size or crc & 0xffffffff!=info.CRC:
            raise ValidationError("ZIP 实际大小、结束标记或 CRC 不正确")
    except (OSError,ValueError,struct.error,zlib.error,UnicodeError) as exc:
        if isinstance(exc,ValidationError):
            raise
        raise ValidationError(f"ZIP 解压失败：{exc}") from exc


def read_member(z,info,limit):
    return b"".join(iter_member(z,info,limit))

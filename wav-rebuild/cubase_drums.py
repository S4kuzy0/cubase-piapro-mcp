"""Create sfizz instrument loops through the installed Cubase bridge file API."""
import hashlib
import struct
import tempfile
from pathlib import Path
import sys
from lxml import etree
from cubase_piapro_mcp import midiloop


def load_vital(root, preset):
    slot, = root.xpath('.//member[@name="Synth Slot"]')
    plugin, = slot.xpath('./member[@name="Plugin"]')
    uid, = plugin.xpath('./member[@name="Plugin UID"]/string')
    old_uid = uid.get("value")
    raw = preset.read_bytes()
    uid_value = raw[8:40].decode().upper()
    if old_uid != midiloop.SFIZZ_MULTI_UID or uid_value != "56535456697461766974616C00000000".upper():
        raise ValueError("Unexpected instrument identity.")
    table, = struct.unpack_from("<Q",raw,40)
    label, where, size = struct.unpack_from("<4sQQ",raw,table+8)
    if raw[table:table+4] != b"List" or label != b"Comp" or where+size > table:
        raise ValueError("Unexpected VST3 state index.")
    state, = plugin.xpath('./bin[@name="audioComponent"]')
    state.text = raw[where:where+size].hex().upper()
    uid.set("value",uid_value)
    for name,value in {"Plugin Name":"Vital","IDString":uid_value+"-0","Audio Output Count":"1"}.items():
        plugin.find(f'./*[@name="{name}"]').set("value",value)
    for route in (slot.find('./list[@name="Output Channels"]'),
                  plugin.find('./list[@name="Audio Output Arrangement"]')):
        del route[1:]
    # sfizz's eight parameter bindings refer to IDs belonging to sfizz.
    for entries in root.xpath('.//obj[@name="QCDestinations"]/list'):
        del entries[:]
    for child in list(plugin):
        if child.get("name") in {"Quick Control","Editor Size Count","Editor Width","Editor Height","Editor Name"}:
            plugin.remove(child)
    if any(old_uid in item for item in root.xpath('//@value')):
        raise ValueError("The template contains an unhandled sfizz reference.")


def export(output, template, bpm):
    source = output/"Arrangement.mid"
    loops = output/"Cubase"
    loops.mkdir()
    banks = sorted((output/"Drums").glob("*.sfz"))
    patches = sorted((output/"Vital").glob("*.vstpreset"))
    with tempfile.TemporaryDirectory(dir=output) as work:
        scratch = Path(work)/"temporary.sfz"
        scratch.write_text("<region> sample=*sine",encoding="ascii")
        for patch in banks+patches:
            file = loops/(patch.stem+".midiloop")
            is_vital = patch.suffix == ".vstpreset"
            bank = scratch if is_vital else patch
            midiloop.create(str(template),hashlib.sha256(template.read_bytes()).hexdigest(),
                            str(source),hashlib.sha256(source.read_bytes()).hexdigest(),
                            patch.stem,str(bank),str(file))
            check = midiloop.inspect(str(file))
            if check["name"] != patch.stem or Path(check["sfz_path"]) != bank or check["note_count"] < 1:
                raise ValueError("Cubase loop readback failed.")
            parser = etree.XMLParser(resolve_entities=False,no_network=True)
            doc = etree.parse(str(file),parser)
            tempo, = doc.xpath('//*[@name="MusicalTempo"]')
            tempo.set("value",str(bpm))
            if is_vital:
                load_vital(doc,patch)
            doc.write(str(file),encoding="UTF-8",xml_declaration=True)


if __name__ == "__main__":
    export(Path(sys.argv[1]),Path(sys.argv[2]),float(sys.argv[3]))

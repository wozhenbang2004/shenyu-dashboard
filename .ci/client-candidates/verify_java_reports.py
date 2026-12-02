import sys
import xml.etree.ElementTree as ET
r = ET.parse(sys.argv[1]).getroot()
print(r.attrib, flush=True)
assert int(r.attrib['tests']) >= int(sys.argv[2]), 'regression tests did not all execute'
assert int(r.attrib['failures']) == 0
assert int(r.attrib['errors']) == 0
assert int(r.attrib['skipped']) == 0

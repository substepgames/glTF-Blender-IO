"""Functional test of the glTF exporter 'REF' image format, with bpy stubbed."""
import sys
import os
import types
import logging
import shutil
from unittest.mock import MagicMock

# --- stub bpy before importing addon code ---
bpy = MagicMock()
bpy.path.abspath.side_effect = lambda p, library=None: os.path.join(
    '/tmp', os.path.relpath(p)) if p.startswith('//') else p
sys.modules['bpy'] = bpy

# stub mathutils (Blender-only module)
mathutils = MagicMock()
sys.modules['mathutils'] = mathutils

# --- build package tree so relative imports resolve without running __init__.py ---
BASE = '/workspace/addons/io_scene_gltf2'

def make_pkg(name, path):
    m = types.ModuleType(name)
    m.__path__ = [path]
    m.__package__ = name
    sys.modules[name] = m
    return m

make_pkg('io_scene_gltf2', BASE)
make_pkg('io_scene_gltf2.blender', BASE + '/blender')
make_pkg('io_scene_gltf2.blender.com', BASE + '/blender/com')
make_pkg('io_scene_gltf2.blender.exp', BASE + '/blender/exp')
make_pkg('io_scene_gltf2.blender.exp.material', BASE + '/blender/exp/material')
make_pkg('io_scene_gltf2.io', BASE + '/io')
make_pkg('io_scene_gltf2.io.com', BASE + '/io/com')
make_pkg('io_scene_gltf2.io.exp', BASE + '/io/exp')

import importlib
image = importlib.import_module('io_scene_gltf2.blender.exp.material.image')
texture = importlib.import_module('io_scene_gltf2.blender.exp.material.texture')

# --- test fixtures ---
ROOT = '/tmp/ref_test'
shutil.rmtree(ROOT, ignore_errors=True)
os.makedirs(ROOT + '/img')
os.makedirs(ROOT + '/out')
for f in ('mytex.png', 'photo.jpg', 'lossy.webp', 'mr.png', 'lossy2.webp'):
    open(ROOT + '/img/' + f, 'wb').close()

warnings = []

class FakeLog:
    def warning(self, msg):
        warnings.append(msg)
    def error(self, msg):
        raise AssertionError('unexpected export error: %s' % msg)

class FakeSocket:
    """Mimics a bpy NodeSocket just enough for gather_*"""
    def __init__(self, identifier):
        self.identifier = identifier
        self.name = identifier
        self.socket = self
        self.id_data = types.SimpleNamespace(library=None)

class FakeImage:
    def __init__(self, name, filepath, source='FILE'):
        self.name = name
        self.filepath = filepath
        self.filepath_raw = filepath
        self.source = source
        self.channels = 4
        self.is_dirty = False
        self.packed_file = None
        self.library = None

class FakeTextureNode:
    def __init__(self, img):
        self.image = img
        self.group_path = []
        self.shader_node = types.SimpleNamespace(image=img)

def make_settings(fmt='REF', **kw):
    s = {
        'gltf_image_format': fmt,
        'gltf_format': 'GLTF_SEPARATE',
        'gltf_filedirectory': ROOT + '/out',
        'gltf_keep_original_textures': False,
        'gltf_add_compressed_images': False,
        'gltf_compressed_images_type': 'WEBP',
        'gltf_compressed_images_fallback': True,
        'gltf_unused_images': False,
        'log': FakeLog(),
        'exported_images': {},
        'image_names': [],
        'user_extensions': {},
        'gltf_user_extensions': [],
    }
    s.update(kw)
    return s

def patch_texture_node(img):
    """Make get_texture_node_from_socket return the given image for any socket."""
    image.get_texture_node_from_socket = lambda socket, export_settings: (
        FakeTextureNode(img) if img is not None else None)

passed = 0
def check(cond, msg):
    global passed
    assert cond, msg
    passed += 1
    print('  ok -', msg)

# =======================================================================
print('Test 1: REF mode, png source -> uri reference, no image data')
img = FakeImage('mytex.png', ROOT + '/img/mytex.png')
patch_texture_node(img)
settings = make_settings()
sockets = (FakeSocket('Base Color'),)

g_image, g_export_image, g_factor, g_udim = image.gather_image(sockets, None, False, settings)
check(g_image is not None, 'image was created')
check(g_image.uri == '../img/mytex.png', 'uri references original file relative to export dir: %s' % g_image.uri)
check(g_image.buffer_view is None, 'no buffer view (no image data written)')
check(g_image.mime_type == 'image/png', 'mime type derived from extension')
check(g_image.name == 'mytex.png', 'name taken from original image')
check(g_factor is None and g_udim is None, 'no factor, no udim')

# =======================================================================
print('Test 2: REF mode, jpeg/webp source -> correct mime type')
img = FakeImage('photo.jpg', ROOT + '/img/photo.jpg')
patch_texture_node(img)
g_image, *_ = image.gather_image((FakeSocket('Base Color'),), None, False, make_settings())
check(g_image.mime_type == 'image/jpeg', 'jpeg mime')
check(g_image.uri == '../img/photo.jpg', 'jpeg uri')

img = FakeImage('lossy.webp', ROOT + '/img/lossy.webp')
patch_texture_node(img)
g_image, *_ = image.gather_image((FakeSocket('Base Color'),), None, False, make_settings())
check(g_image.mime_type == 'image/webp', 'webp mime')

# =======================================================================
print('Test 3: REF mode, image file cannot be found -> no image (no invalid reference)')
img = FakeImage('gone.png', ROOT + '/img/gone.png')
patch_texture_node(img)
g_image, g_export, g_factor, g_udim = image.gather_image((FakeSocket('Base Color'),), None, False, make_settings())
check(g_image is None, 'image dropped when original file missing')

# =======================================================================
print('Test 4: REF mode, generated image -> skipped')
img = FakeImage('gen', '', source='GENERATED')
patch_texture_node(img)
g_image, *_ = image.gather_image((FakeSocket('Base Color'),), None, False, make_settings())
check(g_image is None, 'generated image skipped')

# =======================================================================
print('Test 5: REF mode, UDIM/tiled image -> skipped with warning')
warnings.clear()
img = FakeImage('tile', ROOT + '/img/tile.<UDIM>.png', source='TILED')
patch_texture_node(img)
g_image, *_ = image.gather_image((FakeSocket('Base Color'),), None, False, make_settings())
check(g_image is None, 'UDIM image skipped')
check(any('UDIM' in w for w in warnings), 'warning logged for UDIM')

# =======================================================================
print('Test 6: full gather_texture -> texture with source, no extensions')
from io_scene_gltf2.io.com import gltf2_io_extensions
texture.get_texture_node_from_socket = image.get_texture_node_from_socket  # same fake
texture.gather_sampler = lambda *a, **kw: None  # skip sampler gathering
img = FakeImage('mr.png', ROOT + '/img/mr.png')
patch_texture_node(img)
settings = make_settings()
sockets = (FakeSocket('Base Color'),)
tex, factor, udim = texture.gather_texture(sockets, None, False, settings)
check(tex is not None, 'texture created')
check(tex.source is not None, 'texture source set')
check(tex.source.uri == '../img/mr.png', 'texture source uri references original')
check(tex.source.buffer_view is None, 'texture source has no buffer view')
check(not tex.extensions, 'no extensions for plain png reference')

# =======================================================================
print('Test 7: full gather_texture with webp source -> KHR_texture_webp extension')
img = FakeImage('lossy2.webp', ROOT + '/img/lossy2.webp')
patch_texture_node(img)
settings = make_settings()
tex, factor, udim = texture.gather_texture((FakeSocket('Base Color'),), None, False, settings)
check(tex is not None, 'texture created for webp reference')
check(tex.source is None, 'source removed (moved to extension)')
check(tex.extensions is not None and 'EXT_texture_webp' in tex.extensions,
      'EXT_texture_webp extension present: %s' % (list(tex.extensions.keys()) if tex.extensions else None))
check(tex.extensions['EXT_texture_webp'].extension['source'].uri == '../img/lossy2.webp',
      'extension source references original webp')

# =======================================================================
print('Test 8: dispatch - REF uses reference path, other formats use normal data path')
import io_scene_gltf2.blender.exp.material.image as im
calls = {'ref': 0, 'normal': 0}

def spy_ref(sockets, export_settings):
    calls['ref'] += 1
    return None, None, None, None

def spy_get_image_data(sockets, use_tile, is_data, export_settings):
    calls['normal'] += 1
    from io_scene_gltf2.blender.exp.material.encode_image import ExportImage
    ei = ExportImage()
    return ei, None  # empty -> gather_image returns None early

im.__dict__['__gather_reference_image'] = spy_ref
im.__dict__['__get_image_data'] = spy_get_image_data

image.gather_image((FakeSocket('Base Color'),), None, False, make_settings('REF'))
check(calls['ref'] == 1 and calls['normal'] == 0, 'REF format uses reference path only')

image.gather_image((FakeSocket('Base Color'),), None, False, make_settings('AUTO'))
check(calls['normal'] == 1 and calls['ref'] == 1, 'AUTO format uses normal path, not REF path')

print('\nALL %d CHECKS PASSED' % passed)
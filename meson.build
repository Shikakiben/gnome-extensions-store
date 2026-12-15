project('gnome-extensions-store', version: '0.1.0', meson_version: '>= 0.62.0')

app_id = 'org.tunaos.ExtensionsStore'
python = import('python').find_installation('python3')
gnome = import('gnome')

prefix = get_option('prefix')
datadir = prefix / get_option('datadir')
pkgdatadir = datadir / meson.project_name()

install_subdir('extstore', install_dir: pkgdatadir, exclude_directories: ['__pycache__'])

conf = configuration_data()
conf.set('PYTHON', python.full_path())
conf.set('pkgdatadir', pkgdatadir)
conf.set('datadir', datadir)
configure_file(input: 'bin/gnome-extensions-store.in', output: 'gnome-extensions-store',
               configuration: conf, install: true, install_dir: get_option('bindir'),
               install_mode: 'rwxr-xr-x')

install_data('data' / app_id + '.desktop', install_dir: datadir / 'applications')
install_data('data' / app_id + '.metainfo.xml', install_dir: datadir / 'metainfo')
install_data('data' / app_id + '.mime.xml', install_dir: datadir / 'mime' / 'packages', rename: app_id + '.xml')
install_data('data' / app_id + '.ShellKeys.gschema.xml', install_dir: datadir / 'glib-2.0' / 'schemas')
install_data('data' / app_id + '.TunaKeys.gschema.xml', install_dir: datadir / 'glib-2.0' / 'schemas')
install_subdir('data/icons/hicolor', install_dir: datadir / 'icons')

desktop_validate = find_program('desktop-file-validate', required: false)
if desktop_validate.found()
  test('desktop file', desktop_validate, args: [meson.current_source_dir() / 'data' / app_id + '.desktop'])
endif
appstreamcli = find_program('appstreamcli', required: false)
if appstreamcli.found()
  test('metainfo', appstreamcli, args: ['validate', '--no-net', '--explain',
       meson.current_source_dir() / 'data' / app_id + '.metainfo.xml'])
endif
test('core', python, args: ['-m', 'unittest', 'tests.test_core'], workdir: meson.current_source_dir())

gnome.post_install(glib_compile_schemas: true, gtk_update_icon_cache: true, update_desktop_database: true)

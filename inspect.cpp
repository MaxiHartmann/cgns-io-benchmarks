#include "cube.hpp"
#include CGIO_HEADER
#include <iostream>

void inspect_grid(const char* path) {
    int file, cgio, bases;
    float file_version;
    char backend_version[CGIO_MAX_VERSION_LENGTH + 1] = {};
    check(cg_open(path, CG_MODE_READ, &file));
    check(cg_version(file, &file_version));
    check(cg_get_cgio(file, &cgio));
    if (cgio_library_version(cgio, backend_version) != 0)
        backend_version[0] = '\0';
    check(cg_nbases(file, &bases));
    std::uint64_t zone_count = 0, vertices = 0, coordinate_arrays = 0;
    for (int b = 1; b <= bases; ++b) {
        char name[33];
        int cell_dim, physical_dim, zones;
        check(cg_base_read(file, b, name, &cell_dim, &physical_dim));
        check(cg_nzones(file, b, &zones));
        zone_count += zones;
        for (int z = 1; z <= zones; ++z) {
            CGNS_ENUMT(ZoneType_t) type;
            cgsize_t size[9] = {};
            int coordinates;
            check(cg_zone_type(file, b, z, &type));
            check(cg_zone_read(file, b, z, name, size));
            check(cg_ncoords(file, b, z, &coordinates));
            vertices += vertex_count(size, type == CGNS_ENUMV(Structured) ? cell_dim : 1);
            coordinate_arrays += coordinates;
        }
    }
    check(cg_close(file));
    std::cout << "cgns_header_version=" << CGNS_VERSION << '\n'
              << "cgns_file_version=" << file_version << '\n'
              << "backend_library_version=" << backend_version << '\n'
              << "bases=" << bases << '\n'
              << "zones=" << zone_count << '\n'
              << "vertices=" << vertices << '\n'
              << "coordinate_arrays=" << coordinate_arrays << '\n';
}

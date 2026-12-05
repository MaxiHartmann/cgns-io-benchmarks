#include CGNS_HEADER
#include CGIO_HEADER

#include <array>
#include <chrono>
#include <cstdint>
#include <filesystem>
#include <iomanip>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>
#include <sys/resource.h>
#include <vector>

using Clock = std::chrono::steady_clock;

struct Sample {
    std::uint64_t values = 0;
    int file_type = 0;
};

void check(int status) {
    if (status != CG_OK)
        throw std::runtime_error(cg_get_error());
}

std::size_t vertex_count(const cgsize_t* extents, int dimensions) {
    std::size_t count = 1;
    for (int d = 0; d < dimensions; ++d) {
        if (extents[d] <= 0 ||
            static_cast<std::uintmax_t>(extents[d]) > std::vector<double>().max_size() / count)
            throw std::runtime_error("Invalid or oversized coordinate array");
        count *= static_cast<std::size_t>(extents[d]);
    }
    return count;
}

Sample read_grid(const char* path) {
    int file, bases;
    Sample sample;
    check(cg_open(path, CG_MODE_READ, &file));
    check(cg_get_file_type(file, &sample.file_type));
    check(cg_nbases(file, &bases));
    for (int b = 1; b <= bases; ++b) {
        char name[33];
        int cell_dim, physical_dim, zones;
        check(cg_base_read(file, b, name, &cell_dim, &physical_dim));
        check(cg_nzones(file, b, &zones));
        for (int z = 1; z <= zones; ++z) {
            CGNS_ENUMT(ZoneType_t) type;
            cgsize_t size[9] = {}, first[3] = {1, 1, 1};
            int coordinates;
            check(cg_zone_type(file, b, z, &type));
            check(cg_zone_read(file, b, z, name, size));
            check(cg_ncoords(file, b, z, &coordinates));
            if (coordinates == 0)
                continue;
            const int dimensions = type == CGNS_ENUMV(Structured) ? cell_dim : 1;
            // Allocate once per zone and reuse the buffer for each coordinate.
            std::vector<double> buffer(vertex_count(size, dimensions));
            for (int c = 1; c <= coordinates; ++c) {
                CGNS_ENUMT(DataType_t) stored_type;
                check(cg_coord_info(file, b, z, c, &stored_type, name));
                check(cg_coord_read(file, b, z, name, CGNS_ENUMV(RealDouble),
                                    first, size, buffer.data()));
                sample.values += buffer.size();
            }
        }
    }
    check(cg_close(file));
    if (sample.values == 0)
        throw std::runtime_error("No grid coordinates found");
    return sample;
}

Sample write_grid(const char* path, int type, cgsize_t n,
                  const std::array<std::vector<double>, 3>& coords) {
    int file, base, zone, coordinate;
    const cgsize_t size[9] = {n, n, n, n - 1, n - 1, n - 1, 0, 0, 0};
    const char* names[] = {"CoordinateX", "CoordinateY", "CoordinateZ"};
    check(cg_set_file_type(type));
    check(cg_open(path, CG_MODE_WRITE, &file));
    check(cg_base_write(file, "Base", 3, 3, &base));
    check(cg_zone_write(file, base, "Cube", size, CGNS_ENUMV(Structured), &zone));
    for (int c = 0; c < 3; ++c)
        check(cg_coord_write(file, base, zone, CGNS_ENUMV(RealDouble), names[c],
                             coords[c].data(), &coordinate));
    check(cg_close(file));
    return {3 * static_cast<std::uint64_t>(coords[0].size()), type};
}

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

double seconds(timeval time) {
    return time.tv_sec + time.tv_usec / 1e6;
}

template <typename Operation>
void measure(Operation operation) {
    rusage before{}, after{};
    if (getrusage(RUSAGE_SELF, &before) != 0)
        throw std::runtime_error("getrusage failed");
    const auto start = Clock::now();
    const Sample result = operation();
    const double wall = std::chrono::duration<double>(Clock::now() - start).count();
    if (getrusage(RUSAGE_SELF, &after) != 0)
        throw std::runtime_error("getrusage failed");

    const double user = seconds(after.ru_utime) - seconds(before.ru_utime);
    const double system = seconds(after.ru_stime) - seconds(before.ru_stime);
    const char* backend = result.file_type == CG_FILE_HDF5 ? "hdf5" :
                          result.file_type == CG_FILE_ADF ? "adf" : "other";
    std::cout << backend << ',' << result.values * sizeof(double) << ','
              << std::setprecision(9) << wall << ',' << user << ',' << system << '\n';
}

int main(int argc, char** argv) {
    try {
        if (argc == 3 && std::string(argv[1]) == "read") {
            measure([&] { return read_grid(argv[2]); });
        } else if (argc == 3 && std::string(argv[1]) == "inspect") {
            inspect_grid(argv[2]);
        } else if (argc == 5 && std::string(argv[1]) == "write") {
            const std::string backend = argv[2];
            if (backend != "adf" && backend != "hdf5")
                throw std::runtime_error("Backend must be adf or hdf5");
            const std::string input = argv[3];
            std::size_t parsed;
            const auto edge = std::stoll(input, &parsed);
            if (parsed != input.size() || edge < 2 || edge > std::numeric_limits<cgsize_t>::max())
                throw std::runtime_error("Grid edge must be a representable integer of at least 2");
            if (std::filesystem::exists(std::filesystem::symlink_status(argv[4])))
                throw std::runtime_error("Output already exists");

            const auto n = static_cast<cgsize_t>(edge);
            const cgsize_t extents[] = {n, n, n};
            const auto count = vertex_count(extents, 3);
            const auto width = static_cast<std::size_t>(n);
            std::array<std::vector<double>, 3> coords;
            for (auto& axis : coords)
                axis.resize(count);
            // CGNS structured coordinates use the first index as the fastest varying.
            for (std::size_t i = 0; i < count; ++i) {
                coords[0][i] = i % width;
                coords[1][i] = (i / width) % width;
                coords[2][i] = (i / width) / width;
            }
            const int type = backend == "adf" ? CG_FILE_ADF : CG_FILE_HDF5;
            measure([&] { return write_grid(argv[4], type, n, coords); });
        } else {
            throw std::runtime_error(
                "Usage: cgns_io {read|inspect} FILE | cgns_io write {adf|hdf5} EDGE FILE");
        }
    } catch (const std::exception& error) {
        std::cerr << "cgns_io: " << error.what() << '\n';
        return 1;
    }
}

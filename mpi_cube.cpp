#include "cube.hpp"
#include <pcgnslib.h>
#include <algorithm>
#include <filesystem>
#include <iomanip>
#include <iostream>
#include <sys/resource.h>

#if !CG_BUILD_PARALLEL
#error "cgns_io_mpi requires a parallel CGNS installation"
#endif

static rusage usage() {
    rusage result{};
    if (getrusage(RUSAGE_SELF, &result))
        throw std::runtime_error("getrusage failed");
    return result;
}

static double seconds(timeval t) { return t.tv_sec + t.tv_usec / 1e6; }

void inspect_grid(const char* path);

int main(int argc, char** argv) {
    if (argc == 3 && std::string(argv[1]) == "inspect") {
        try {
            inspect_grid(argv[2]);
            return 0;
        } catch (const std::exception& error) {
            std::cerr << error.what() << '\n';
            return 1;
        }
    }
    MPI_Init(&argc, &argv);
    int rank, ranks;
    MPI_Comm_rank(MPI_COMM_WORLD, &rank);
    MPI_Comm_size(MPI_COMM_WORLD, &ranks);
    try {
        if (argc != 4 || (std::string(argv[1]) != "write" && std::string(argv[1]) != "read"))
            throw std::runtime_error("Usage: cgns_io_mpi {write|read} EDGE FILE");
        const bool write = std::string(argv[1]) == "write";
        const auto n = parse_edge(argv[2]);
        if (n < ranks)
            throw std::runtime_error("Use at most one rank per Z plane");
        if (rank == 0 && write && std::filesystem::exists(std::filesystem::symlink_status(argv[3])))
            throw std::runtime_error("Output already exists");

        const cgsize_t extra = n % ranks;
        const cgsize_t start = (n / ranks) * rank + std::min<cgsize_t>(rank, extra);
        const cgsize_t depth = n / ranks + (rank < extra);
        const cgsize_t lo[] = {1, 1, start + 1}, hi[] = {n, n, start + depth};
        const cgsize_t extents[] = {n, n, depth};
        const auto count = vertex_count(extents, 3);
        std::array<std::vector<double>, 3> coords;
        if (write)
            coords = cube_coordinates(n, start, depth);

        check(cgp_mpi_comm(MPI_COMM_WORLD));
        check(cgp_pio_mode(CGP_COLLECTIVE));
        MPI_Barrier(MPI_COMM_WORLD);
        const auto before = usage();
        const auto begin = MPI_Wtime();
        int file, base = 1, zone = 1;
        check(cgp_open(argv[3], write ? CG_MODE_WRITE : CG_MODE_READ, &file));
        const char* names[] = {"CoordinateX", "CoordinateY", "CoordinateZ"};
        if (write) {
            const cgsize_t size[] = {n,n,n,n-1,n-1,n-1,0,0,0};
            check(cg_base_write(file, "Base", 3, 3, &base));
            check(cg_zone_write(file, base, "Cube", size, CGNS_ENUMV(Structured), &zone));
            for (int c = 0; c < 3; ++c) {
                int id;
                check(cgp_coord_write(file, base, zone, CGNS_ENUMV(RealDouble), names[c], &id));
                check(cgp_coord_write_data(file, base, zone, id, lo, hi, coords[c].data()));
            }
        } else {
            cgsize_t size[9] = {};
            char name[33];
            int dim, physical_dim, arrays;
            CGNS_ENUMT(ZoneType_t) type;
            check(cg_base_read(file, base, name, &dim, &physical_dim));
            check(cg_zone_type(file, base, zone, &type));
            check(cg_zone_read(file, base, zone, name, size));
            check(cg_ncoords(file, base, zone, &arrays));
            if (dim != 3 || type != CGNS_ENUMV(Structured) || arrays != 3 ||
                size[0] != n || size[1] != n || size[2] != n)
                throw std::runtime_error("Expected a benchmark cube matching EDGE");
            std::vector<double> buffer(count);
            for (int c = 0; c < 3; ++c) {
                CGNS_ENUMT(DataType_t) stored;
                check(cg_coord_info(file, base, zone, c+1, &stored, name));
                if (stored != CGNS_ENUMV(RealDouble) || std::string(name) != names[c])
                    throw std::runtime_error("Unexpected cube coordinates");
                check(cgp_coord_read_data(file, base, zone, c+1, lo, hi, buffer.data()));
            }
        }
        check(cgp_close(file));
        const double elapsed = MPI_Wtime() - begin;
        const auto after = usage();
        const double cpu[] = {seconds(after.ru_utime) - seconds(before.ru_utime),
                              seconds(after.ru_stime) - seconds(before.ru_stime)};
        double wall, total_cpu[2];
        MPI_Reduce(&elapsed, &wall, 1, MPI_DOUBLE, MPI_MAX, 0, MPI_COMM_WORLD);
        MPI_Reduce(cpu, total_cpu, 2, MPI_DOUBLE, MPI_SUM, 0, MPI_COMM_WORLD);
        if (rank == 0)
            std::cout << "hdf5," << 3ULL * sizeof(double) * n * n * n << ','
                      << std::setprecision(9) << wall << ',' << total_cpu[0] << ',' << total_cpu[1] << '\n';
    } catch (const std::exception& error) {
        std::cerr << "rank " << rank << ": " << error.what() << '\n';
        MPI_Abort(MPI_COMM_WORLD, 1);
        return 1;
    }
    MPI_Finalize();
}

#pragma once
#include CGNS_HEADER
#include <array>
#include <vector>
#include <string>
#include <limits>
#include <cstdint>
#include <stdexcept>

inline void check(int status) {
    if (status != CG_OK)
        throw std::runtime_error(cg_get_error());
}

inline std::size_t vertex_count(const cgsize_t* extents, int dimensions) {
    std::size_t count = 1;
    for (int d = 0; d < dimensions; ++d) {
        if (extents[d] <= 0 ||
            static_cast<std::uintmax_t>(extents[d]) > std::vector<double>().max_size() / count)
            throw std::runtime_error("Invalid or oversized coordinate array");
        count *= static_cast<std::size_t>(extents[d]);
    }
    return count;
}

inline cgsize_t parse_edge(const std::string& input) {
    std::size_t parsed;
    const auto edge = std::stoll(input, &parsed);
    if (parsed != input.size() || edge < 2 || edge > std::numeric_limits<cgsize_t>::max())
        throw std::runtime_error("Grid edge must be a representable integer of at least 2");
    return static_cast<cgsize_t>(edge);
}

inline auto cube_coordinates(cgsize_t edge, cgsize_t first_z, cgsize_t depth) {
    const cgsize_t extents[] = {edge, edge, depth};
    const auto count = vertex_count(extents, 3);
    std::array<std::vector<double>, 3> coords;
    for (auto& axis : coords)
        axis.resize(count);
#ifdef _OPENMP
#pragma omp parallel for schedule(static)
#endif
    for (cgsize_t z = 0; z < depth; ++z) {
        for (cgsize_t y = 0; y < edge; ++y) {
            auto index = (static_cast<std::size_t>(z) * edge + y) * edge;
            for (cgsize_t x = 0; x < edge; ++x, ++index) {
                coords[0][index] = x;
                coords[1][index] = y;
                coords[2][index] = first_z + z;
            }
        }
    }
    return coords;
}

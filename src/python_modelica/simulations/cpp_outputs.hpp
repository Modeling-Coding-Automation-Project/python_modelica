#pragma once

#include <pybind11/numpy.h>
#include <cmath>
#include <vector>

namespace pm::outputs {

namespace py = pybind11;
using Column = py::array_t<double, py::array::c_style>;

// Resolve each component once per visit. Keep paths, never a reference to
// the simulator or a snapshot of its components, in the reusable plan.
struct Group {
    std::vector<py::str> path;
    std::vector<py::str> fields;
    std::vector<Column> columns;
};

inline py::cpp_function prepare(const py::dict &layout, const py::object &columns) {
    const bool record = !columns.is_none();
    std::vector<Group> groups;
    for (auto entry : layout) {
        Group group;
        for (auto key : entry.first.cast<py::tuple>())
            group.path.push_back(key.cast<py::str>());
        for (auto field : entry.second.cast<py::dict>()) {
            group.fields.push_back(field.second.cast<py::str>());
            if (record) {
                auto array = columns[field.first];
                if (!Column::check_(array))
                    throw py::type_error("Expected a contiguous float64 output column");
                group.columns.push_back(array.cast<Column>());
            }
        }
        groups.push_back(std::move(group));
    }
    // Python attribute access needs the GIL. The two passes have different
    // schedules: check all live signals, record only requested columns.
    return py::cpp_function([groups = std::move(groups), record](py::object simulator, py::ssize_t index) mutable {
        for (auto &group : groups) {
            auto owner = simulator;
            for (const auto &key : group.path)
                owner = py::getattr(owner, key);
            for (std::size_t i = 0; i < group.fields.size(); ++i) {
                auto value = py::getattr(owner, group.fields[i]);
                const double x = PyFloat_AsDouble(value.ptr());
                if (x == -1. && PyErr_Occurred())
                    throw py::error_already_set();
                if (record) {
                    auto &column = group.columns[i];
                    if (column.ndim() != 1 || index < 0 || index >= column.size())
                        throw py::index_error("Invalid recording index or column shape");
                    column.mutable_data()[index] = x;
                } else if (!std::isfinite(x)) {
                    return false;
                }
            }
        }
        return true;
    }, py::arg("simulator"), py::arg("index") = 0);
}

} // namespace pm::outputs

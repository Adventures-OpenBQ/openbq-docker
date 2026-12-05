"""Exercise published ArcGIS and serialized OpenBB fields in the IMF chart builders."""
import unittest
from openbb_imf.views.port_watch_charts import build_disruption_sankey, build_disruptions_map


class PortWatchChartFields(unittest.TestCase):
    def test_canonical_and_arcgis_coordinates_in_one_map(self):
        figure = build_disruptions_map([
            dict(latitude=-8.3101, longitude=121.3517, html_name="Earthquake in Indonesia", alertlevel="RED"),
            dict(lat=0.0, long=0.0, eventname="Origin", alertlevel="GREEN"),
            dict(latitude=None, longitude=5.0, eventname="Incomplete", alertlevel="ORANGE"),
        ])
        self.assertEqual([t.name for t in figure.data], ["Red", "Green"])
        self.assertEqual(list(figure.data[0].lat), [-8.3101])
        self.assertEqual(list(figure.data[0].lon), [121.3517])
        self.assertIn("Earthquake in Indonesia", figure.data[0].customdata[0][0])
        self.assertEqual(list(figure.data[1].lon), [0.0])

    def test_no_georeferenced_rows_keep_message(self):
        figure = build_disruptions_map([dict(latitude=None, longitude=5, alertlevel="RED")])
        self.assertEqual(len(figure.data), 0)
        self.assertEqual(figure.layout.annotations[0].text, "No georeferenced disruptions to display.")

    def test_populated_sankey_preserves_label_space_after_workspace_formatting(self):
        from openbb_imf.imf_views import ImfViews

        _, content = ImfViews.imf_portwatch_disruption_sankey(
            obbject_item=[dict(source=0, target=1, perc_disaster_capacity=1.25,
                               source_port="Atapupu (Indonesia)", target_port="Ende (Indonesia)")]
        )
        trace = content["data"][0]
        margins = content["layout"]["margin"]
        self.assertEqual((margins["l"], margins["r"]), (16, 16))
        self.assertEqual((trace["node"]["pad"], trace["textfont"]["size"]), (22, 14))

    def test_model_arcgis_and_missing_labels_preserve_real_edges(self):
        figure = build_disruption_sankey([
            dict(source=0, target=1, perc_disaster_capacity=1.25, source_port="Atapupu", target_port="Ende"),
            dict(source=1, target=2, perc_disaster_capacity=2.5, from_="Ende", to_="Surabaya"),
            dict(source=3, target=4, perc_disaster_capacity=3.0, source_port_id="port77"),
        ], "Selected disruption")
        trace = figure.data[0]
        self.assertEqual(list(trace.node.label), ["Atapupu", "Ende", "Surabaya", "port77", "node4"])
        self.assertEqual(list(trace.link.value), [1.25, 2.5, 3.0])
        self.assertEqual(list(trace.link.target), [1, 2, 4])


if __name__ == "__main__":
    unittest.main()

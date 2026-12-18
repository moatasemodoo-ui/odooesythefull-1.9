{
    "name": "FlousFlow POS Camera Scanner",
    "summary": "Adds a camera barcode scanning button to Odoo 19 Point of Sale",
    "version": "19.0.1.0.0",
    "category": "Point of Sale",
    "license": "LGPL-3",
    "depends": ["point_of_sale"],
    "assets": {
        "point_of_sale._assets_pos": [
            "flousflow_pos_camera_scanner/static/src/js/camera_scanner.js",
            "flousflow_pos_camera_scanner/static/src/xml/pos_camera_button.xml",
        ],
    },
    "installable": True,
    "application": False,
}

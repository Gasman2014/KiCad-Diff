
var keysDown = {};

var pan_zoom_diff;
var pan_zoom_hash1;
var pan_zoom_hash2;


function toFixed(value, precision)
{
    var power = Math.pow(10, precision || 0);
    return String(Math.round(value * power) / power);
}

function log_pan_zoom_state(label, pan_zoom_object)
{
    if (!pan_zoom_object) {
        console.log("[kidiff fit] " + label, "pan_zoom_object is null");
        return;
    }

    var sizes = pan_zoom_object.getSizes();
    var svg = document.getElementById('svg-compo-diff');
    var rect = svg.getBoundingClientRect();
    var style = window.getComputedStyle(svg);

    console.log("[kidiff fit] " + label, {
        width: sizes.width,
        height: sizes.height,
        viewBox: sizes.viewBox,
        relativeZoom: pan_zoom_object.getZoom(),
        absoluteZoom: sizes.realZoom,
        computedFitScale: Math.min(
            sizes.width / sizes.viewBox.width,
            sizes.height / sizes.viewBox.height
        ),
        pan: pan_zoom_object.getPan(),
        svgRect: {width: rect.width, height: rect.height},
        display: style.display,
        visibility: style.visibility
    });
}

var content_bounds_cache = {};
var FIT_MARGIN = 0.98;

function valid_rect(rect)
{
    return rect
        && isFinite(rect.x)
        && isFinite(rect.y)
        && isFinite(rect.width)
        && isFinite(rect.height)
        && rect.width > 0
        && rect.height > 0;
}

function rect_union(a, b)
{
    if (!valid_rect(a)) {
        return b;
    }

    if (!valid_rect(b)) {
        return a;
    }

    var x1 = Math.min(a.x, b.x);
    var y1 = Math.min(a.y, b.y);
    var x2 = Math.max(a.x + a.width, b.x + b.width);
    var y2 = Math.max(a.y + a.height, b.y + b.height);

    return {x: x1, y: y1, width: x2 - x1, height: y2 - y1};
}

function get_svg_view_box(svg)
{
    var view_box = svg.viewBox && svg.viewBox.baseVal;

    if (view_box && view_box.width > 0 && view_box.height > 0) {
        return {
            x: view_box.x,
            y: view_box.y,
            width: view_box.width,
            height: view_box.height
        };
    }

    var width = parseFloat(svg.getAttribute("width"));
    var height = parseFloat(svg.getAttribute("height"));

    if (isFinite(width) && isFinite(height) && width > 0 && height > 0) {
        return {x: 0, y: 0, width: width, height: height};
    }

    return null;
}

function get_svg_content_bounds(svg)
{
    var bounds = null;

    try {
        bounds = svg.getBBox();
    } catch (error) {
        bounds = null;
    }

    // Some browsers do not expose getBBox() on the root SVG element.
    if (!valid_rect(bounds)) {
        var groups = svg.getElementsByTagName("g");

        for (var i = 0; i < groups.length; i++) {
            try {
                bounds = rect_union(bounds, groups[i].getBBox());
            } catch (error) {
                // Ignore groups that cannot be measured.
            }
        }
    }

    if (!valid_rect(bounds)) {
        return null;
    }

    return {
        x: bounds.x,
        y: bounds.y,
        width: bounds.width,
        height: bounds.height
    };
}

function get_image_href(image)
{
    var href = image.getAttribute("href");

    if (!href) {
        href = image.getAttributeNS("http://www.w3.org/1999/xlink", "href");
    }

    return href;
}

function get_image_element_box(image)
{
    var box = null;

    try {
        box = image.getBBox();
    } catch (error) {
        box = null;
    }

    if (valid_rect(box)) {
        return {x: box.x, y: box.y, width: box.width, height: box.height};
    }

    return null;
}

function map_source_rect_to_image_rect(source_rect, source_view_box, image_box)
{
    // The <image> element uses the default preserveAspectRatio="xMidYMid meet".
    var scale = Math.min(
        image_box.width / source_view_box.width,
        image_box.height / source_view_box.height
    );

    var offset_x = image_box.x
        + (image_box.width - source_view_box.width * scale) / 2
        - source_view_box.x * scale;
    var offset_y = image_box.y
        + (image_box.height - source_view_box.height * scale) / 2
        - source_view_box.y * scale;

    return {
        x: offset_x + source_rect.x * scale,
        y: offset_y + source_rect.y * scale,
        width: source_rect.width * scale,
        height: source_rect.height * scale
    };
}

function get_image_content_bounds(image)
{
    var href = get_image_href(image);

    if (!href) {
        return Promise.resolve(null);
    }

    var url = new URL(href, window.location.href).href;
    var image_box = get_image_element_box(image);

    if (!valid_rect(image_box)) {
        return Promise.resolve(null);
    }

    if (content_bounds_cache[url]) {
        return Promise.resolve(map_source_rect_to_image_rect(
            content_bounds_cache[url].source_bounds,
            content_bounds_cache[url].source_view_box,
            image_box
        ));
    }

    return fetch(url, {credentials: "same-origin"})
        .then(function(response) {
            if (!response.ok) {
                throw new Error("HTTP " + response.status + " for " + url);
            }

            return response.text();
        })
        .then(function(text) {
            var document_parser = new DOMParser();
            var svg_document = document_parser.parseFromString(text, "image/svg+xml");

            if (svg_document.querySelector("parsererror")) {
                throw new Error("Could not parse " + url);
            }

            var source_svg = svg_document.documentElement;
            var source_view_box = get_svg_view_box(source_svg);

            var holder = document.createElement("div");
            holder.style.cssText = "position:absolute;left:-100000px;top:-100000px;"
                + "width:1px;height:1px;overflow:hidden;visibility:hidden;";
            document.body.appendChild(holder);

            try {
                var live_svg = document.importNode(source_svg, true);
                holder.appendChild(live_svg);

                var source_bounds = get_svg_content_bounds(live_svg);

                if (!source_view_box) {
                    source_view_box = get_svg_view_box(live_svg);
                }

                if (!valid_rect(source_bounds) || !source_view_box) {
                    return null;
                }

                content_bounds_cache[url] = {
                    source_bounds: source_bounds,
                    source_view_box: source_view_box
                };

                return map_source_rect_to_image_rect(
                    source_bounds,
                    source_view_box,
                    image_box
                );
            } finally {
                holder.remove();
            }
        });
}

function get_images_content_bounds(images)
{
    var promises = [];

    for (var i = 0; i < images.length; i++) {
        promises.push(
            get_image_content_bounds(images[i]).catch(function(error) {
                console.warn("[kidiff fit] could not measure image", error);
                return null;
            })
        );
    }

    return Promise.all(promises).then(function(bounds_list) {
        var bounds = null;

        for (var i = 0; i < bounds_list.length; i++) {
            bounds = rect_union(bounds, bounds_list[i]);
        }

        return bounds;
    });
}

function fit_to_content(pan_zoom_object, images)
{
    return get_images_content_bounds(images).then(function(content_bounds) {
        if (!valid_rect(content_bounds)) {
            console.warn("[kidiff fit] content bounds unavailable, falling back to fit()");
            pan_zoom_object.fit();
            pan_zoom_object.center();
            return;
        }

        var sizes = pan_zoom_object.getSizes();
        var viewport_width = sizes.width;
        var viewport_height = sizes.height;

        var scale = Math.min(
            viewport_width / content_bounds.width,
            viewport_height / content_bounds.height
        ) * FIT_MARGIN;

        var current_absolute_zoom = sizes.realZoom;
        var current_relative_zoom = pan_zoom_object.getZoom();
        var original_zoom = current_absolute_zoom / current_relative_zoom;
        var relative_zoom = scale / original_zoom;

        console.log("[kidiff fit] content bounds", {
            content: content_bounds,
            viewport: {width: viewport_width, height: viewport_height},
            scale: scale,
            relativeZoom: relative_zoom
        });

        pan_zoom_object.zoom(relative_zoom);

        // zoom() may clamp the requested level. Use the resulting scale so the
        // content is still centred correctly.
        var actual_scale = pan_zoom_object.getSizes().realZoom;
        var pan_x = (viewport_width - content_bounds.width * actual_scale) / 2
            - content_bounds.x * actual_scale;
        var pan_y = (viewport_height - content_bounds.height * actual_scale) / 2
            - content_bounds.y * actual_scale;

        pan_zoom_object.pan({x: pan_x, y: pan_y});
    });
}

function setCookie(cname, cvalue, exdays)
{
    const d = new Date();
    d.setTime(d.getTime() + (exdays * 24 * 60 * 60 * 1000));
    var expires = "expires=" + d.toUTCString();
    document.cookie = cname + "=" + cvalue + ";" + expires + ";path=/";
}

function getCookie(cname)
{
    name = cname + "=";
    decodedCookie = decodeURIComponent(document.cookie);
    ca = decodedCookie.split(';');
    for (i = 0; i < ca.length; i++)
    {
        c = ca[i];
        while (c.charAt(0) == ' ') {
            {
                c = c.substring(1);
            }
        }
        if (c.indexOf(name) == 0) {
            {
                return c.substring(name.length, c.length);
            }
        }
    }
    return "";
}

function save_svg_pan_zoom_settings(pan_zoom_oject, cname_base)
{
    panx   = pan_zoom_oject.getPan().x;
    pany   = pan_zoom_oject.getPan().y;
    width  = pan_zoom_oject.getSizes().width;
    height = pan_zoom_oject.getSizes().height;
    zoom   = pan_zoom_oject.getSizes().realZoom;

    // console.log(toFixed(width, 2), toFixed(height, 2), toFixed(zoom, 2), toFixed(panx, 2), toFixed(pany, 2));

    setCookie(cname_base + "_panx",   panx,   1);
    setCookie(cname_base + "_pany",   pany,   1);
    setCookie(cname_base + "_width",  width,  1);
    setCookie(cname_base + "_height", height, 1);
    setCookie(cname_base + "_zoom",   zoom,   1);

    return {panx, pany, width, height, zoom}
}

function retrieve_svg_pan_zoom_settings(pan_zoom_oject, cname_base)
{
    panx   = getCookie(cname_base + "_panx");
    pany   = getCookie(cname_base + "_pany");
    width  = getCookie(cname_base + "_width");
    height = getCookie(cname_base + "_height");
    zoom   = getCookie(cname_base + "_zoom");

    // console.log(toFixed(width, 2), toFixed(height, 2), toFixed(zoom, 2), toFixed(panx, 2), toFixed(pany, 2));

    if (panx === undefined || panx === null) {
        panx = pan_zoom_oject.getPan().x;
    }

    if (pany === undefined || panx === null) {
        pany = pan_zoom_oject.getPan().y;
    }

    if (width === undefined || panx === null) {
        width = pan_zoom_oject.getSizes().width;
    }

    if (height === undefined || panx === null) {
        height = pan_zoom_oject.getSizes().height;
    }

    if (zoom === undefined || panx === null) {
        zoom = pan_zoom_oject.getSizes().realZoom;
    }

    pan_zoom_oject.zoom(zoom);
    pan_zoom_oject.pan({x: panx, y: pany});

    return {panx, pany, width, height, zoom}
}

window.onkeydown = function(e)
{
    keysDown[e.key] = true;

    if (keysDown.ArrowLeft)
    {
        keysDown = {};
        document.location.href = previous_page; // this variable is in the html
    }

    if (keysDown.ArrowRight)
    {
        keysDown = {};
        document.location.href = next_page; // this variable is in the html
    }

    if (keysDown.h || keysDown.H || e.which === 32) {
        keysDown = {};
        document.location.href = homepage;
    }

    if (keysDown.f || keysDown.F) {
        keysDown = {};
        pan_zoom_diff.resetZoom();
        pan_zoom_diff.center();
        pan_zoom_hash1.resetZoom();
        pan_zoom_hash1.center();
        pan_zoom_hash2.resetZoom();
        pan_zoom_hash2.center();
    }

    if (keysDown.ArrowUp || event.key === ']')
    {
        keysDown = {};

        tabs = $("input:radio[name='tabbed']");
        selected_tab = tabs.index(tabs.filter(':checked'));

        new_index = selected_tab + 1;
        if (new_index >= tabs.length) {
            new_index = 0;
        }

        tabs[new_index].checked = true;
    }

    if (keysDown.ArrowDown || event.key === '[')
    {
        keysDown = {};

        tabs = $("input:radio[name='tabbed']");
        selected_tab = tabs.index(tabs.filter(':checked'));

        new_index = selected_tab - 1;
        if (new_index < 0) {
            new_index = tabs.length-1;
        }

        tabs[new_index].checked = true;
    }

};

window.onload = function()
{
    document.getElementById('svg-compo-diff').style.visibility = "hidden";
    document.getElementById('hash1_image').style.visibility = "hidden";
    document.getElementById('hash2_image').style.visibility = "hidden";

    pan_zoom_diff = svgPanZoom(
        '#svg-compo-diff', {
            zoomEnabled: true,
            controlIconsEnabled: false,
            //center: true,
            minZoom: 1,
            maxZoom: 20,
            zoomScaleSensitivity: 0.1,
            fit: false,
            viewportSelector: '.svg-pan-zoom_diff-viewport',
            eventsListenerElement: document.querySelector('#svg-compo-diff .svg-pan-zoom_diff-viewport')
        }
    );

    document.getElementById('diff-zoom-in').addEventListener(
        'click', function(ev) {
            ev.preventDefault();
            pan_zoom_diff.zoomIn();
        }
    );

    document.getElementById('diff-zoom-out').addEventListener(
        'click', function(ev) {
            ev.preventDefault();
            pan_zoom_diff.zoomOut();
        }
    );

    document.getElementById('diff-reset').addEventListener(
        'click', function(ev) {
            ev.preventDefault();
            pan_zoom_diff.resetZoom();
            pan_zoom_diff.center();
        }
    );

    log_pan_zoom_state("initialized", pan_zoom_diff);

    document.getElementById('diff-fit').addEventListener(
        'click', function(ev) {
            ev.preventDefault();

            log_pan_zoom_state("before fit", pan_zoom_diff);

            var images = document.querySelectorAll('#svg-compo-diff image');

            fit_to_content(pan_zoom_diff, images)
                .then(function() {
                    log_pan_zoom_state("after content fit", pan_zoom_diff);
                })
                .catch(function(error) {
                    console.error("[kidiff fit] failed", error);
                });
        }
    );

    retrieve_svg_pan_zoom_settings(pan_zoom_diff, "pan_zoom_diff");

    pan_zoom_diff.setOnZoom(function(level)
    {
        save_svg_pan_zoom_settings(pan_zoom_diff, "pan_zoom_diff");
    });

    pan_zoom_diff.setOnPan(function(point){
        save_svg_pan_zoom_settings(pan_zoom_diff, "pan_zoom_diff");
    });


    //==========================================================

    pan_zoom_hash1 = svgPanZoom(
        '#hash1_image', {
            zoomEnabled: true,
            center: true,
            minZoom: 1.0,
            maxZoom: 20,
            controlIconsEnabled: false,
            zoomScaleSensitivity: 0.1,
            fit: false
        }
    );

    document.getElementById('hash1-zoom-in').addEventListener(
        'click', function(ev) {
            ev.preventDefault();
            pan_zoom_hash1.zoomIn();
        }
    );

    document.getElementById('hash1-zoom-out').addEventListener(
        'click', function(ev) {
            ev.preventDefault();
            pan_zoom_hash1.zoomOut();
        }
    );

    document.getElementById('hash1-reset').addEventListener(
        'click', function(ev) {
            ev.preventDefault();
            pan_zoom_hash1.resetZoom();
        }
    );

    retrieve_svg_pan_zoom_settings(pan_zoom_hash1, "pan_zoom_hash1");

    pan_zoom_hash1.setOnZoom(function(level)
    {
        pan_zoom_hash2.zoom(level);
        pan_zoom_hash2.pan(pan_zoom_hash1.getPan());
        save_svg_pan_zoom_settings(pan_zoom_hash1, "pan_zoom_hash1");
    });

    pan_zoom_hash1.setOnPan(function(point)
    {
        pan_zoom_hash2.pan(point);
        save_svg_pan_zoom_settings(pan_zoom_hash1, "pan_zoom_hash1");
    });


    //==========================================================

    pan_zoom_hash2 = svgPanZoom(
        '#hash2_image', {
            zoomEnabled: true,
            center: true,
            minZoom: 1.0,
            maxZoom: 20,
            controlIconsEnabled: false,
            zoomScaleSensitivity: 0.1,
            fit: false
        }
    );

    document.getElementById('hash2-zoom-in').addEventListener(
        'click', function(ev) {
            ev.preventDefault();
            pan_zoom_hash2.zoomIn();
        }
    );

    document.getElementById('hash2-zoom-out').addEventListener(
        'click', function(ev) {
            ev.preventDefault();
            pan_zoom_hash2.zoomOut();
        }
    );

    document.getElementById('hash2-reset').addEventListener(
        'click', function(ev) {
            ev.preventDefault();
            pan_zoom_hash2.resetZoom();
        }
    );

    retrieve_svg_pan_zoom_settings(pan_zoom_hash2, "pan_zoom_hash2");

    pan_zoom_hash2.setOnZoom(function(level)
    {
        pan_zoom_hash1.zoom(level);
        pan_zoom_hash1.pan(pan_zoom_hash2.getPan());
        save_svg_pan_zoom_settings(pan_zoom_hash2, "pan_zoom_hash2");
    });

    pan_zoom_hash2.setOnPan(function(point)
    {
        pan_zoom_hash1.pan(point);
        save_svg_pan_zoom_settings(pan_zoom_hash2, "pan_zoom_hash2");
    });


    //===========================

    document.getElementById('svg-compo-diff').style.visibility = "visible";
    document.getElementById('hash1_image').style.visibility = "visible";
    document.getElementById('hash2_image').style.visibility = "visible";

    log_pan_zoom_state("visible", pan_zoom_diff);

};

// Hide fields with missing images
function imgError(image_id)
{
    // image.onerror = null;
    console.log("ID", image_id)
    document.getElementById(image_id).onerror = null;
    document.getElementById(image_id).style.display = "none";
    return true;
}
